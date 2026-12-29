"""Characterization of selected v1.8.3 metric-phase rules, NOT the Argo controller.

Inputs are already classified measurement phases, not query values. Explicit
interval assumed, no dry-run, aggregate AnalysisRun, scheduling or termination.
"""
import json
import sys
from pathlib import Path
from telemetry_replay import exact
from gatelab import count, unique_keys, reject_constant

PHASES={'Successful','Failed','Inconclusive','Error'}
KEYS={'failure_limit','inconclusive_limit','consecutive_error_limit','consecutive_success_limit','count'}

def validate(p):
    exact(p,KEYS,'reference policy')
    if type(p['failure_limit']) is not int or p['failure_limit'] < -1:
        raise ValueError('failure_limit must be >= -1')
    for k in KEYS-{'failure_limit','count'}:
        if not count(p[k]): raise ValueError(f'invalid {k}')
    if p['count'] is not None and (not count(p['count']) or p['count']==0):
        raise ValueError('count must be positive or null')
    if p['failure_limit']==-1 and p['consecutive_success_limit']==0:
        raise ValueError('both decision limits disabled')

def phase(p, totals, success_streak, error_streak):
    # Independent model of the reachable, sequential completed-measurement subset.
    # Error samples do not consume count; thresholds are strict greater-than.
    if error_streak>p['consecutive_error_limit']: return 'Error'
    if totals['Inconclusive']>p['inconclusive_limit']: return 'Inconclusive'
    if p['failure_limit']>=0 and totals['Failed']>p['failure_limit']: return 'Failed'
    need=p['consecutive_success_limit']
    if need and success_streak>=need: return 'Successful'
    n=sum(totals[k] for k in PHASES-{'Error'})
    if p['count'] is not None and n>=p['count']:
        if not need: return 'Successful'
        return 'Failed' if p['failure_limit']==-1 else 'Inconclusive'
    return 'Running'

def replay(p, measurements):
    validate(p)
    if not isinstance(measurements,list) or any(not isinstance(m,str) or m not in PHASES for m in measurements):
        raise ValueError('measurements must be an array of classified completed phases')
    totals=dict.fromkeys(sorted(PHASES),0); success=error=0; trace=[]; state='Pending'
    for i,m in enumerate(measurements,1):
        if state in PHASES:
            trace.append({'index':i,'measurement':m,'phase':state,'evaluated':False}); continue
        totals[m]+=1
        success=success+1 if m=='Successful' else 0
        error=error+1 if m=='Error' else 0
        state=phase(p,totals,success,error)
        trace.append({'index':i,'measurement':m,'phase':state,'evaluated':True,'totals':dict(totals),
                      'consecutive_success':success,'consecutive_error':error,
                      'count':sum(totals[k] for k in PHASES-{'Error'})})
    return {'phase':state,'trace':trace}

def run_suite(s):
    exact(s,{'ref','cases'},'suite')
    if s['ref']!='v1.8.3': raise ValueError('unsupported upstream ref')
    cases=[]
    for c in s['cases']:
        exact(c,{'name','policy','measurements','expected','source'},'case')
        r=replay(c['policy'],c['measurements'])
        cases.append({'name':c['name'],'source':c['source'],'expected':c['expected'],**r,
                      'match':r['phase']==c['expected']})
    return {'ref':s['ref'],'cases':cases,'summary':{'total':len(cases),'mismatches':sum(not c['match'] for c in cases)}}

if __name__=='__main__':
    try:
        if len(sys.argv)!=2: raise ValueError('usage: python argo_reference.py reference-suite.json')
        r=run_suite(json.loads(Path(sys.argv[1]).read_text(),object_pairs_hook=unique_keys,parse_constant=reject_constant))
        print(json.dumps(r,indent=2,sort_keys=True)); sys.exit(int(r['summary']['mismatches']>0))
    except (ValueError,TypeError,OSError) as e:
        print(f'Invalid input: {e}',file=sys.stderr);sys.exit(2)
