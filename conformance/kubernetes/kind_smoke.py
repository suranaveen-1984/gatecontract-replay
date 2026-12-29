"""Opt-in node-based smoke suite; creates/deletes only its own named kind cluster."""
import argparse
import hashlib
import json
import os
import re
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
ARGO_TAG="quay.io/argoproj/argo-rollouts:v1.8.3"
ARGO_IMAGE=ARGO_TAG+"@sha256:2b7be18bd6a3ce627ce0ed63d49e9166720c0b3409404266bbadabd15474d28a"
IMAGE="docker.io/library/python:3.12.8-alpine@sha256:ba13ef990f6e5d13014e9e8d04c02a8fdb0fe53d6dccf6e19147f316e6cc3a84"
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

def pin_controller_manifest(raw, expected_sha=ARGO_SHA):
    """Verify release bytes before replacing exactly its controller image reference."""
    if hashlib.sha256(raw).hexdigest()!=expected_sha:
        raise RuntimeError('Argo release manifest hash mismatch')
    # Match only the image field in the release's workload, not schema field names.
    pattern=rb'(?m)^([ \t]*(?:- )?image: )'+re.escape(ARGO_TAG.encode())+rb'([ \t]*)(?=\r?$)'
    pinned,count=re.subn(pattern,lambda m:m.group(1)+ARGO_IMAGE.encode()+m.group(2),raw)
    if count!=1:
        raise RuntimeError(f'expected exactly one Argo controller image field; found {count}')
    return pinned

def ready_image_receipts(pods, container_name, expected_ref):
    """Require exact requested digest and a ready runtime image ID for the workload."""
    receipts=[]
    for pod in pods:
        statuses={s['name']:s for s in pod.get('status',{}).get('containerStatuses',[])}
        for c in pod.get('spec',{}).get('containers',[]):
            if c['name']!=container_name:
                continue
            if c['image']!=expected_ref:
                raise RuntimeError(f'unexpected image reference for {container_name}')
            st=statuses.get(container_name,{})
            if st.get('ready') and st.get('imageID'):
                receipts.append({'pod':pod['metadata']['name'],'container':container_name,
                                 'requested_image':expected_ref,'image_id':st['imageID']})
    if not receipts:
        raise RuntimeError(f'no ready image receipt for {container_name}')
    return receipts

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
            pinned=pin_controller_manifest(manifest.read_bytes())
            pinned_manifest=Path(temp)/'argo-pinned.yaml'
            pinned_manifest.write_bytes(pinned)
            # Mark attempted before creation, so a partial creation is also cleaned up.
            started=True
            cmd(['kind','create','cluster','--name',cluster,'--image',NODE,'--kubeconfig',str(config),'--wait','120s'],240)
            k('create','namespace','argo-rollouts',ns='default')
            k('apply','-f',str(pinned_manifest),ns='argo-rollouts')
            k('rollout','status','deployment/argo-rollouts','--timeout=180s',ns='argo-rollouts',timeout=200)
            k('create','namespace',NS,ns='default')
            f=Path(temp)/'fixtures.json';f.write_text(json.dumps(fixtures()))
            k('apply','-f',str(f))
            k('rollout','status','deployment/gate-metrics','--timeout=120s',timeout=140)
            image_receipts={'controller':ready_image_receipts(
                json.loads(k('get','pods','-o','json',ns='argo-rollouts'))['items'],
                'argo-rollouts',ARGO_IMAGE),
                'provider':ready_image_receipts(json.loads(k('get','pods','-l','app=gate-metrics','-o','json'))['items'],
                                                'web',IMAGE)}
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
                image_receipts[name]=ready_image_receipts(
                    json.loads(k('get','pods','-l','app='+name,'-o','json'))['items'],'app',IMAGE)
                statuses.append(result); (output/f'{name}.json').write_text(json.dumps(result,indent=2))
            (output/'image-receipts.json').write_text(json.dumps(image_receipts,indent=2))
            (output/'summary.json').write_text(json.dumps({"passed":len(statuses),"cluster":cluster,"node":NODE,
                "argo_manifest_sha256":ARGO_SHA,"pinned_manifest_sha256":hashlib.sha256(pinned).hexdigest(),
                "argo_image":ARGO_IMAGE,"workload_image":IMAGE},indent=2))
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
