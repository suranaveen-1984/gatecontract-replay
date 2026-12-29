"""Compare two offline recovery policies on identical observations.

Reports lifecycle transitions and masked changes without asserting that a
changed decision is better or worse. No deployment operation is performed.
"""
import copy
import hashlib
import json
import sys
from pathlib import Path
from recovery_replay import replay, validate_recovery, TERMINAL
from telemetry_replay import exact
from gatelab import unique_keys, reject_constant

DECISION_FIELDS = ('state', 'reason', 'action_result', 'used_for_metrics')
CONTEXT_FIELDS = ('effective_health','elapsed_seconds','hold_elapsed_seconds',
                  'hold_started_at','automatic_rechecks','manual_reanalyses',
                  'failure_counts','failure_streaks','healthy_streak',
                  'route_observations')

def digest(o):
    return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def diff(base,candidate,windows):
    validate_recovery(base); validate_recovery(candidate)
    if set(base['regression']['routes'])!=set(candidate['regression']['routes']):
        raise ValueError('route sets must match for comparative replay')
    if base['cadence_seconds']!=candidate['cadence_seconds']:
        raise ValueError('cadence must match; resampling is not implemented')
    a=replay(base,windows); b=replay(candidate,windows)
    changes=[]
    for x,y in zip(a['windows'],b['windows'],strict=True):
        decision={k:{'baseline':x[k],'candidate':y[k]} for k in DECISION_FIELDS if x[k]!=y[k]}
        context={k:{'baseline':x[k],'candidate':y[k]} for k in CONTEXT_FIELDS if x[k]!=y[k]}
        if decision or context:
            changes.append({'slot':x['index'],'decision_changes':decision,'context_changes':context})
    def first(trace, pred):
        return next((w['index'] for w in trace if pred(w)),None)
    def summary(r):
        w=r['windows']
        return {'state':r['state'],'outcome':r['outcome'],
                'first_terminal_slot':first(w,lambda x:x['state'] in TERMINAL),
                'first_pass_slot':first(w,lambda x:x['state']=='pass'),
                'first_escalation_slot':first(w,lambda x:x['state']=='escalated'),
                'first_runtime_block_slot':first(w,lambda x:x['state']=='runtime_blocked'),
                'first_confirmation_required_slot':first(w,lambda x:x['state']=='awaiting_confirmation')}
    sa,sb=summary(a),summary(b)
    first_decision=next((c['slot'] for c in changes if c['decision_changes']),None)
    transition=sa['state']!=sb['state']
    verdict=sa['outcome']!=sb['outcome']
    return {'observations_sha256':digest(windows),'baseline_policy_sha256':digest(base),
            'candidate_policy_sha256':digest(candidate),'baseline':sa,'candidate':sb,
            'final_state_changed':transition,'aggregate_outcome_changed':verdict,
            'first_decision_change_slot':first_decision,
            'masked_decision_change':not transition and first_decision is not None,
            'masked_state_change':not verdict and transition,
            'context_only_change':first_decision is None and bool(changes),
            'changes':changes}

def patch_policy(base,patch):
    p=copy.deepcopy(base)
    if not isinstance(patch,dict) or not patch: raise ValueError('nonempty patch required')
    for k,v in patch.items():
        if k not in p: raise ValueError('unknown recovery policy field')
        if k=='regression':
            if not isinstance(v,dict) or not v: raise ValueError('regression patch required')
            for key,value in v.items():
                if key not in p[k]: raise ValueError('unknown regression policy field')
                p[k][key]=copy.deepcopy(value)
        else: p[k]=copy.deepcopy(v)
    validate_recovery(p)
    return p

def run_suite(s, sources):
    exact(s,{'schema','variants','expectations'},'comparison suite')
    if s['schema']!='policy-diff-1': raise ValueError('unsupported schema')
    base=sources['policy']; by={c['name']:c for c in sources['scenarios']}
    if len(by)!=len(sources['scenarios']): raise ValueError('duplicate scenarios')
    variants={}
    for v in s['variants']:
        exact(v,{'name','patch'},'variant')
        if not isinstance(v['name'],str) or not v['name'].strip() or v['name'] in variants: raise ValueError('invalid or duplicate variant')
        variants[v['name']]=patch_policy(base,v['patch'])
    if not variants: raise ValueError('variants required')
    expectations={}
    allowed={'baseline_state','candidate_state','first_decision_change_slot','masked_decision_change','masked_state_change','candidate_first_pass_slot','candidate_first_escalation_slot','candidate_first_terminal_slot'}
    for e in s['expectations']:
        exact(e,{'variant','scenario','expected'},'expectation')
        key=(e['variant'],e['scenario'])
        if key in expectations or key[0] not in variants or key[1] not in by: raise ValueError('invalid or duplicate expectation key')
        if not isinstance(e['expected'],dict) or not e['expected'] or set(e['expected'])-allowed: raise ValueError('invalid expectation fields')
        expectations[key]=e['expected']
    rows=[]
    for name,p in variants.items():
        for scenario,c in by.items():
            r=diff(base,p,c['windows'])
            expected=expectations.get((name,scenario))
            actual={'baseline_state':r['baseline']['state'],'candidate_state':r['candidate']['state'],
                    'first_decision_change_slot':r['first_decision_change_slot'],
                    'masked_decision_change':r['masked_decision_change'],'masked_state_change':r['masked_state_change'],
                    'candidate_first_pass_slot':r['candidate']['first_pass_slot'],
                    'candidate_first_escalation_slot':r['candidate']['first_escalation_slot'],
                    'candidate_first_terminal_slot':r['candidate']['first_terminal_slot']}
            assertions=[] if expected is None else [{'field':k,'expected':v,'actual':actual[k],'match':actual[k]==v} for k,v in expected.items()]
            rows.append({'variant':name,'scenario':scenario,**r,'expectations':assertions,
                         'matches_expected':None if expected is None else all(a['match'] for a in assertions)})
    baseline_mismatches=[c['name'] for c in sources['scenarios'] if replay(base,c['windows'])['state']!=c['expected_state']]
    return {'schema':s['schema'],'baseline_policy':base,'candidate_policies':variants,
            'fixture_sha256':digest(sources),'comparison_suite_sha256':digest(s),'comparisons':rows,
            'summary':{'comparisons':len(rows),'labeled_comparisons':sum(r['matches_expected'] is not None for r in rows),
                       'assertions':sum(len(r['expectations']) for r in rows),
                       'mismatches':sum(r['matches_expected'] is False for r in rows),
                       'baseline_mismatches':baseline_mismatches,
                       'aggregate_outcome_changes':sum(r['aggregate_outcome_changed'] for r in rows),
                       'final_state_changes':sum(r['final_state_changed'] for r in rows),
                       'masked_decision_changes':sum(r['masked_decision_change'] for r in rows),
                       'masked_state_changes':sum(r['masked_state_change'] for r in rows),
                       'context_only_changes':sum(r['context_only_change'] for r in rows)}}

def load_sources(root):
    def load(p): return json.loads(p.read_text(),object_pairs_hook=unique_keys,parse_constant=reject_constant)
    x=load(root/'examples/recovery-suite.json')
    x['scenarios']+=load(root/'examples/policy-diff-extra-scenarios.json')
    return x

if __name__=='__main__':
    try:
        root=Path(__file__).resolve().parent
        def load(p): return json.loads(p.read_text(),object_pairs_hook=unique_keys,parse_constant=reject_constant)
        result=run_suite(load(root/'examples/policy-diff-suite.json'),load_sources(root))
        print(json.dumps(result,indent=2,sort_keys=True)); sys.exit(int(bool(result['summary']['mismatches'] or result['summary']['baseline_mismatches'])))
    except (ValueError,TypeError,OSError) as e:
        print(f'Invalid suite: {e}',file=sys.stderr);sys.exit(2)
