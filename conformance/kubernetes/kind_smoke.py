"""Opt-in node-based smoke suite; creates/deletes only its own named kind cluster."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import urllib.request
import uuid

NODE="kindest/node:v1.29.4@sha256:3abb816a5b1061fb15c6e9e60856ec40d56b7b52bcea5f5f1350bc6e2320b6f8"
ARGO_URL="https://github.com/argoproj/argo-rollouts/releases/download/v1.8.3/install.yaml"
ARGO_SHA="6f4f581dab41450ca623a03d246156fa7fa79901f7f01693c5df66f7557fc145"
IMAGE="python:3.12.8-alpine"
NS="gatecontract-test"
CASES={"good":("Successful","Healthy"),"bad":("Failed","Degraded"),"unknown":("Inconclusive","Paused")}
SERVER="""import json
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        value=self.path.strip('/')
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(json.dumps({'value':value}).encode())
HTTPServer(('0.0.0.0',8080),Handler).serve_forever()
"""

def metadata(name):return {"name":name,"namespace":NS}
def fixtures():
    labels={"app":"gate-metrics"}
    items=[
      {"apiVersion":"apps/v1","kind":"Deployment","metadata":metadata("gate-metrics"),"spec":{"replicas":1,"selector":{"matchLabels":labels},"template":{"metadata":{"labels":labels},"spec":{"containers":[{"name":"web","image":IMAGE,"command":["python","-u","-c",SERVER],"ports":[{"containerPort":8080}],"readinessProbe":{"httpGet":{"path":"/good","port":8080}}}]}}}},
      {"apiVersion":"v1","kind":"Service","metadata":metadata("gate-metrics"),"spec":{"selector":labels,"ports":[{"port":8080,"targetPort":8080}]}},
    ]
    for variant in CASES:
        name="gate-"+variant
        labels={"app":name}
        items.append({"apiVersion":"argoproj.io/v1alpha1","kind":"AnalysisTemplate","metadata":metadata(name),"spec":{"metrics":[{"name":"gate","count":1,"failureLimit":0,"inconclusiveLimit":0,"successCondition":'result == "good"',"failureCondition":'result == "bad"',"provider":{"web":{"url":f"http://gate-metrics.{NS}.svc.cluster.local:8080/{variant}","jsonPath":"{$.value}"}}}]}})
        items.append({"apiVersion":"argoproj.io/v1alpha1","kind":"Rollout","metadata":metadata(name),"spec":{"replicas":2,"selector":{"matchLabels":labels},"template":{"metadata":{"labels":labels},"spec":{"containers":[{"name":"app","image":IMAGE,"command":["python","-m","http.server","8081"],"ports":[{"containerPort":8081}],"env":[{"name":"REVISION","value":"1"}],"readinessProbe":{"httpGet":{"path":"/","port":8081}}}]}},"strategy":{"canary":{"steps":[{"setWeight":50},{"analysis":{"templates":[{"templateName":name}]}},{"setWeight":100}]}}}})
    return {"apiVersion":"v1","kind":"List","items":items}

def owned_runs(items,name):
    return [r for r in items if any(o.get('kind')=='Rollout' and o.get('name')==name and o.get('controller') is True for o in r.get('metadata',{}).get('ownerReferences',[]))]

def final_matches(rollout,phase,analysis,expected):
    st=rollout.get('status',{});spec=rollout.get('spec',{})
    if analysis.get('status',{}).get('phase')!=expected or st.get('phase')!=phase:return False
    if phase=='Healthy':
        return bool(st.get('stableRS')) and st.get('stableRS')==st.get('currentPodHash') and st.get('readyReplicas',0)>=spec.get('replicas',0) and st.get('updatedReplicas',0)>=spec.get('replicas',0)
    if phase=='Degraded':return st.get('abort') is True
    return phase=='Paused'

def run(output):
    for exe in ('docker','kind','kubectl'):
        if not shutil.which(exe):raise RuntimeError(f'{exe} required; full smoke not run')
    cluster='gcr-'+uuid.uuid4().hex[:10]
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='gcr-kind-') as temp:
        config=Path(temp)/'kubeconfig'
        ctx='kind-'+cluster
        env=dict(os.environ,KUBECONFIG=str(config))
        def cmd(args,timeout=180):
            return subprocess.check_output(args,env=env,text=True,stderr=subprocess.STDOUT,timeout=timeout)
        def k(*args,ns=NS,timeout=180):
            return cmd(['kubectl','--kubeconfig',str(config),'--context',ctx,'-n',ns,*args],timeout)
        def get(kind,name=None):
            return json.loads(k('get',kind,*([name] if name else []),'-o','json'))
        def wait_for(fn,seconds=180):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                if fn():return
                time.sleep(2)
            raise RuntimeError('unexpected or missing rollout/analysis state before timeout')
        started=False; statuses=[]
        try:
            manifest=Path(temp)/'argo-install.yaml'
            with urllib.request.urlopen(ARGO_URL,timeout=45) as response: manifest.write_bytes(response.read())
            if hashlib.sha256(manifest.read_bytes()).hexdigest()!=ARGO_SHA:raise RuntimeError('Argo release manifest hash mismatch')
            # Mark attempted before creation, so a partial creation is also cleaned up.
            started=True
            cmd(['kind','create','cluster','--name',cluster,'--image',NODE,'--kubeconfig',str(config),'--wait','120s'],240)
            k('create','namespace','argo-rollouts',ns='default')
            k('apply','-f',str(manifest),ns='argo-rollouts')
            k('rollout','status','deployment/argo-rollouts','--timeout=180s',ns='argo-rollouts',timeout=200)
            k('create','namespace',NS,ns='default')
            f=Path(temp)/'fixtures.json';f.write_text(json.dumps(fixtures()))
            k('apply','-f',str(f))
            k('rollout','status','deployment/gate-metrics','--timeout=120s',timeout=140)
            for key in CASES:
                name='gate-'+key
                def initially_ready():
                    r=get('rollout',name);s=r.get('status',{})
                    return s.get('phase')=='Healthy' and s.get('stableRS') and s.get('stableRS')==s.get('currentPodHash') and s.get('readyReplicas',0)>=2
                wait_for(initially_ready)
                if owned_runs(get('analysisruns')['items'],name):raise RuntimeError('unexpected initial analysis')
                patch=[{"op":"replace","path":"/spec/template/spec/containers/0/env/0/value","value":"2"}]
                k('patch','rollout',name,'--type=json','-p',json.dumps(patch))
                expected,phase=CASES[key]
                def check():
                    runs=owned_runs(get('analysisruns')['items'],name);r=get('rollout',name)
                    return len(runs)==1 and final_matches(r,phase,runs[0],expected)
                wait_for(check)
                r=get('rollout',name);a=owned_runs(get('analysisruns')['items'],name)[0]
                result={"case":key,"rollout_phase":r['status']['phase'],"analysis_phase":a['status']['phase'],"rollout_status":r['status'],"analysis_status":a['status']}
                statuses.append(result); (output/f'{name}.json').write_text(json.dumps(result,indent=2))
            (output/'summary.json').write_text(json.dumps({"passed":len(statuses),"cluster":cluster,"node":NODE,"argo_manifest_sha256":ARGO_SHA},indent=2))
        except Exception as e:
            (output/'failure.txt').write_text(str(e))
            if config.exists():
                for resource in ('rollouts','analysisruns','pods'):
                    try:(output/f'debug-{resource}.json').write_text(k('get',resource,'-o','json',timeout=20))
                    except Exception:pass
            raise
        finally:
            if started:
                # Do not touch any existing cluster; this name was generated for this run.
                cmd(['kind','delete','cluster','--name',cluster,'--kubeconfig',str(config)],120)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--run-disposable-cluster',action='store_true',required=True)
    p.add_argument('--output',type=Path,default=Path('kind-evidence'))
    args=p.parse_args();run(args.output)
