"""Offline, synthetic paired-window regression analysis; no network or deployment actions."""
from decimal import Decimal
import hashlib
import json
import sys
from pathlib import Path
from telemetry_replay import exact, validate_policy, validate_signal, POLICY_KEYS, METRICS, HEALTH
from gatelab import count, number, unique_keys, reject_constant

EXTRA = {'max_degradation', 'failure_budget', 'consecutive_failures', 'health_failure_during_warmup'}
LIMITS = {'success_pct':'min_success_pct','error_5xx_pct':'max_5xx_pct','p95_ms':'max_p95_ms','p99_ms':'max_p99_ms'}

def validate(p):
    exact(p, POLICY_KEYS | EXTRA, 'paired policy')
    validate_policy({k:p[k] for k in POLICY_KEYS})
    exact(p['max_degradation'], METRICS, 'max_degradation')
    if any(not number(v) or v<0 for v in p['max_degradation'].values()):
        raise ValueError('degradation tolerances must be nonnegative finite numbers')
    if not count(p['failure_budget']) or not count(p['consecutive_failures']) or p['consecutive_failures']==0:
        raise ValueError('invalid failure budget or consecutive failure requirement')
    if type(p['health_failure_during_warmup']) is not bool:
        raise ValueError('warm-up override must be explicit')

def assess(p, route):
    exact(route, {'baseline','canary'}, 'route')
    b,c=route['baseline'],route['canary']; validate_signal(b,True); validate_signal(c,True)
    bok,cok=b['attempts'][-1]=='ok',c['attempts'][-1]=='ok'
    if not cok or not bok:
        return {'outcome':'inconclusive','reason':'shared_gap' if not bok and not cok else 'canary_gap' if not cok else 'baseline_gap','metrics':{}}
    if b['requests']<p['minimum_baseline_requests'] or c['requests']<p['minimum_requests']:
        return {'outcome':'inconclusive','reason':'insufficient_traffic','metrics':{}}
    details={}
    for m in sorted(METRICS):
        x,y=b['metrics'].get(m),c['metrics'].get(m)
        if x is None or y is None:
            details[m]={'state':'missing'}; continue
        x,y,limit,tolerance=map(lambda n:Decimal(str(n)), (x,y,p[LIMITS[m]],p['max_degradation'][m]))
        delta=x-y if m=='success_pct' else y-x
        b_bad=x<limit if m=='success_pct' else x>limit
        c_bad=y<limit if m=='success_pct' else y>limit
        # A meaningful adverse change is a relative violation or canary-only absolute breach.
        state='regression' if delta>tolerance or (c_bad and not b_bad) else 'shared_adverse' if c_bad and b_bad else 'baseline_adverse' if b_bad else 'healthy'
        details[m]={'state':state,'degradation':str(delta),'unit':'percentage_points' if m.endswith('_pct') else 'ms'}
    states={m['state'] for m in details.values()}
    outcome='fail' if 'regression' in states else 'inconclusive' if states-{'healthy'} else 'pass'
    reason='paired_regression' if outcome=='fail' else 'shared_or_incomplete_evidence' if outcome=='inconclusive' else 'complete_healthy_pair'
    return {'outcome':outcome,'reason':reason,'metrics':details}

def replay(p, windows):
    validate(p)
    if not isinstance(windows,list) or not windows: raise ValueError('windows must be nonempty')
    counts={r:0 for r in p['routes']}; streaks=dict(counts); healthy=0; terminal=None; trace=[]
    for i,w in enumerate(windows,1):
        exact(w, {'index','complete','health','routes'}, 'window')
        if type(w['index']) is not int or w['index']!=i or type(w['complete']) is not bool or w['health'] not in HEALTH: raise ValueError('invalid window')
        exact(w['routes'],set(p['routes']),'route set')
        obs={r:assess(p, v) for r,v in sorted(w['routes'].items())}
        used=False
        if terminal: decision,reason='not_evaluated','earlier_terminal_result'
        elif w['health']=='unhealthy' and (i>p['warmup_windows'] or p['health_failure_during_warmup']):
            decision,reason='fail','independent_health_failure'
        elif i<=p['warmup_windows'] or not w['complete']:
            decision,reason='inconclusive','warmup_or_partial_window'; healthy=0; streaks=dict.fromkeys(streaks,0)
        else:
            used=True
            for r, result in obs.items():
                if result['outcome']=='fail': counts[r]+=1; streaks[r]+=1
                else: streaks[r]=0
            if any(counts[r]>p['failure_budget'] and streaks[r]>=p['consecutive_failures'] for r in counts):
                decision,reason='fail','budget_exceeded_and_consecutive_regression'; healthy=0
            elif any(n>p['failure_budget'] for n in counts.values()):
                decision,reason='inconclusive','exhausted_budget_without_persistence'; healthy=0
            elif w['health']!='healthy' or any(v['outcome']!='pass' for v in obs.values()):
                decision,reason='inconclusive','awaiting_reliable_healthy_evidence'; healthy=0
            else:
                healthy+=1; decision='pass' if healthy>=p['healthy_windows'] else 'inconclusive'; reason='healthy_streak_met' if decision=='pass' else 'awaiting_healthy_streak'
        if decision in ('pass','fail'): terminal=decision
        trace.append({'index':i,'outcome':decision,'reason':reason,'route_observations':obs,'used_for_metric_decision':used,'failure_counts':dict(counts),'failure_streaks':dict(streaks),'healthy_streak':healthy})
    return {'outcome':terminal or 'inconclusive','windows':trace}

def run_suite(s):
    exact(s,{'schema','baseline_policy','candidate_policy','scenarios'},'suite')
    if s['schema']!='paired-regression-1': raise ValueError('unsupported schema')
    a,b=s['baseline_policy'],s['candidate_policy']; validate(a);validate(b)
    if set(a['routes'])!=set(b['routes']): raise ValueError('different route sets')
    if not isinstance(s['scenarios'],list) or not s['scenarios']: raise ValueError('scenarios required')
    records=[]; seen=set()
    for sc in s['scenarios']:
        exact(sc,{'name','windows','expected'},'scenario'); name=sc['name']
        if not isinstance(name,str) or not name.strip() or name in seen: raise ValueError('invalid or duplicate scenario name')
        seen.add(name); exact(sc['expected'],{'baseline','candidate'},'expected')
        if any(v not in ('pass','fail','inconclusive') for v in sc['expected'].values()): raise ValueError('invalid expectations')
        x,y=replay(a,sc['windows']),replay(b,sc['windows'])
        records.append({'name':name,'baseline':x,'candidate':y,'expected':sc['expected'],'changed':x['outcome']!=y['outcome'],'matches_expected':x['outcome']==sc['expected']['baseline'] and y['outcome']==sc['expected']['candidate']})
    return {'schema':s['schema'],'input_sha256':hashlib.sha256(json.dumps(s,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest(),'scenarios':records,'summary':{'total':len(records),'changed':sum(r['changed'] for r in records),'mismatches':sum(not r['matches_expected'] for r in records)}}

if __name__=='__main__':
    try:
        if len(sys.argv)!=2: raise ValueError('usage: python regression_replay.py suite.json')
        result=run_suite(json.loads(Path(sys.argv[1]).read_text(),object_pairs_hook=unique_keys,parse_constant=reject_constant))
        print(json.dumps(result,sort_keys=True,indent=2)); sys.exit(int(result['summary']['mismatches']>0))
    except (ValueError,TypeError,OSError,OverflowError) as e:
        print(f'Invalid suite: {e}',file=sys.stderr); sys.exit(2)
