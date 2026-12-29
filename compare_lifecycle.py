"""Compare a declared Argo metric-phase projection with recovery-policy states.

Not an AnalysisTemplate translator. Mapping is explicit, deliberately limited
to one route and already classified metric observations; no runtime health,
owner action or freshness in the reference unless reflected in the projection.
"""
import json
import sys
from pathlib import Path
from argo_reference import replay as argo_replay
from recovery_replay import replay as recovery_replay
from regression_replay import assess

def compare(s, selections):
    p=s['policy']; g=p['regression']; route='search'
    policy={'failure_limit':g['failure_budget'],'inconclusive_limit':0,'consecutive_error_limit':4,
            'consecutive_success_limit':g['healthy_windows'],'count':None}
    by={c['name']:c for c in s['scenarios']}; records=[]
    for case in selections:
        c=by[case['name']]; raw=c['windows']; observations=[]
        for w in raw[g['warmup_windows']:]:
            # Model a metric with initialDelay, observing only the named route.
            v=assess(g,w['routes'][route])
            phase={'pass':'Successful','fail':'Failed','inconclusive':'Inconclusive'}[v['outcome']]
            if case['gap_phase']=='Error' and v['reason'] in ('shared_gap','canary_gap','baseline_gap'):
                phase='Error'
            observations.append(phase)
        a=argo_replay(policy,observations); b=recovery_replay(p,raw)
        def final_slot(trace, key, terminal, offset=0):
            return next((w['index']+offset for w in trace if w[key] in terminal),None)
        result={'name':case['name'],'gap_phase':case['gap_phase'],'reference_policy':policy,
                'projected_measurements':observations,'reference_phase':a['phase'],
                'reference_terminal_slot':final_slot(a['trace'],'phase',{'Successful','Failed','Inconclusive','Error'},g['warmup_windows']),
                'recovery_state':b['state'],'recovery_terminal_slot':final_slot(b['windows'],'state',{'pass','fail','rolled_back','aborted'}),
                'expected_reference':case['expected_reference'],'expected_recovery':case['expected_recovery'],
                'explanation':case['explanation']}
        result['match']=a['phase']==case['expected_reference'] and b['state']==case['expected_recovery']
        records.append(result)
    return {'reference':'v1.8.3 source-derived metric subset; not an upstream execution',
            'projection':'search route only; post-warmup raw metric pairs; health/intervention/freshness not projected; gaps explicitly classified per case',
            'cases':records,'summary':{'total':len(records),'mismatches':sum(not r['match'] for r in records)}}

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    s=json.loads((root/'examples/recovery-suite.json').read_text())
    selections=json.loads((root/'examples/argo-lifecycle-cases.json').read_text())
    r=compare(s,selections);print(json.dumps(r,indent=2,sort_keys=True));sys.exit(int(r['summary']['mismatches']>0))
