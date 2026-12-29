"""Offline recovery contract. Actions and health are recorded synthetic inputs, never executed."""
import json
import sys
import hashlib
from pathlib import Path
from gatelab import count, unique_keys, reject_constant
from telemetry_replay import exact
from regression_replay import validate, assess

EXTRA = {'hold_slots', 'max_automatic_rechecks', 'max_manual_reanalyses', 'cadence_seconds'}
HEALTH = {'healthy', 'startup_pending', 'degraded', 'unknown'}
ACTIONS = {'none', 'intervene', 'reanalyze', 'confirm', 'override_request', 'rollback', 'abort'}
TERMINAL = {'pass', 'fail', 'rolled_back', 'aborted'}

def validate_recovery(p):
    exact(p, {'regression', *EXTRA}, 'recovery policy')
    validate(p['regression'])
    for k in EXTRA:
        if not count(p[k]) or (k in ('hold_slots','cadence_seconds') and p[k]==0):
            raise ValueError(f'invalid {k}')

def check_action(a):
    exact(a, {'kind','author','reviewer','ticket','reason'}, 'action')
    if a['kind'] not in ACTIONS or any(not isinstance(a[k],str) for k in ('author','reviewer','ticket','reason')):
        raise ValueError('invalid action')
    if a['kind']!='none' and not a['author'].strip():
        raise ValueError('recorded action requires actor')

def replay(p, windows):
    validate_recovery(p); g=p['regression']
    if not isinstance(windows,list) or not windows: raise ValueError('windows required')
    counts=dict.fromkeys(g['routes'],0); streaks=dict(counts)
    healthy=0; state='observing'; hold_start=None; rechecks=0; manual_runs=0
    manual=False; degraded_seen=False; trace=[]
    for i,w in enumerate(windows,1):
        exact(w, {'index','sample_index','complete','health','health_fresh','routes','action'}, 'window')
        if (type(w['index']) is not int or w['index']!=i or not count(w['sample_index'])
            or w['sample_index']>i or type(w['complete']) is not bool
            or w['health'] not in HEALTH or type(w['health_fresh']) is not bool):
            raise ValueError('invalid window or observation identity')
        exact(w['routes'],set(g['routes']),'routes'); check_action(w['action'])
        obs={r:assess(g,v) for r,v in sorted(w['routes'].items())}
        a=w['action']; kind=a['kind']; act='none'; used=False; prior=state
        fresh=w['complete'] and w['sample_index']==i
        health=w['health'] if w['health_fresh'] else 'unknown'
        after=i>g['warmup_windows']
        # Expiration is exclusive: no late sample can auto-resume at the deadline.
        if state not in TERMINAL and hold_start is not None and state not in ('escalated','runtime_blocked'):
            if i-hold_start>=p['hold_slots'] or (i>hold_start and rechecks>=p['max_automatic_rechecks']):
                state='escalated'; healthy=0; streaks=dict.fromkeys(streaks,0)
                expired='hold_deadline_reached' if i-hold_start>=p['hold_slots'] else 'automatic_recheck_cap_reached'
            else: expired=False
        else: expired=False
        if state in TERMINAL:
            reason='earlier_terminal_result'
            if kind!='none': act='rejected_terminal'
        elif kind in ('rollback','abort'):
            state='rolled_back' if kind=='rollback' else 'aborted'; reason='recorded_owner_decision'; act='recorded'
        elif kind=='intervene':
            state='escalated'; reason='recorded_owner_intervention'; act='recorded'; healthy=0; streaks=dict.fromkeys(streaks,0)
        elif health=='degraded' and (after or g['health_failure_during_warmup']):
            degraded_seen=True; state='runtime_blocked'; reason='independent_runtime_degradation'; healthy=0; streaks=dict.fromkeys(streaks,0)
            if kind!='none': act='rejected_runtime_blocked'
        elif after and health=='startup_pending':
            state='runtime_blocked'; reason='readiness_grace_expired'; degraded_seen=True; healthy=0; streaks=dict.fromkeys(streaks,0)
            if kind!='none': act='rejected_runtime_blocked'
        elif kind=='override_request':
            # Review evidence can be captured, but never bypass the gate.
            documented=bool(a['ticket'].strip() and a['reason'].strip())
            independent=bool(a['reviewer'].strip() and a['reviewer'].strip().casefold()!=a['author'].strip().casefold())
            act='recorded_review_only' if documented and (not degraded_seen or independent) and health=='healthy' else 'rejected_override_requirements'
            state='escalated'; reason='override_does_not_authorize_promotion'; healthy=0; streaks=dict.fromkeys(streaks,0)
        elif kind=='reanalyze':
            if state not in ('escalated','runtime_blocked') or manual_runs>=p['max_manual_reanalyses'] or health!='healthy' or not after:
                act='rejected_reanalysis'; reason='reanalysis_not_eligible'
            else:
                manual_runs+=1; manual=True; state='observing'; hold_start=i; rechecks=0; healthy=0; streaks=dict.fromkeys(streaks,0)
                act='recorded'; reason='new_post_recovery_window_required'
        elif state in ('escalated','runtime_blocked'):
            reason=expired if expired else 'owner_reanalysis_required'
            if kind!='none': act='rejected_locked'
        elif not after:
            reason='warmup_grace'; healthy=0
            if kind!='none': act='rejected_warmup'
        else:
            if hold_start is not None and i>hold_start: rechecks+=1
            if fresh:
                used=True
                for r,v in obs.items():
                    if v['outcome']=='fail': counts[r]+=1; streaks[r]+=1
                    else: streaks[r]=0
            else: streaks=dict.fromkeys(streaks,0)
            exhausted=any(n>g['failure_budget'] for n in counts.values())
            persistent=any(counts[r]>g['failure_budget'] and streaks[r]>=g['consecutive_failures'] for r in counts)
            clean=fresh and health=='healthy' and not exhausted and all(v['outcome']=='pass' for v in obs.values())
            if persistent:
                state='fail'; reason='persistent_paired_regression'; healthy=0
            elif clean:
                healthy+=1
                if healthy>=g['healthy_windows']:
                    if manual:
                        if kind=='confirm' and prior=='awaiting_confirmation':
                            state='pass'; reason='fresh_owner_confirmed_recovery'; act='recorded'
                        else:
                            state='awaiting_confirmation'; reason='explicit_confirmation_required'
                    else: state='pass'; reason='healthy_evidence'
                else: state='holding' if hold_start is not None else 'observing'; reason='building_clean_streak'
            else:
                healthy=0; state='holding'
                if hold_start is None: hold_start=i; rechecks=0
                reason='stale_or_partial' if not fresh else 'budget_exhausted' if exhausted else 'unreliable_or_adverse_evidence'
            if kind=='confirm' and act=='none': act='rejected_confirmation'
        trace.append({'index':i,'state':state,'reason':reason,'action_result':act,
                      'elapsed_seconds':(i-1)*p['cadence_seconds'],
                      'hold_elapsed_seconds':None if hold_start is None else (i-hold_start)*p['cadence_seconds'],
                      'telemetry_context':{r:{'baseline':v['baseline']['attempts'][-1], 'canary':v['canary']['attempts'][-1]} for r,v in sorted(w['routes'].items())},
                      'hold_started_at':hold_start,'automatic_rechecks':rechecks,'manual_reanalyses':manual_runs,
                      'route_observations':obs,'failure_counts':dict(counts),'failure_streaks':dict(streaks),
                      'healthy_streak':healthy,'used_for_metrics':used,'effective_health':health})
    return {'state':state,'outcome':'pass' if state=='pass' else 'fail' if state=='fail' else 'inconclusive',
            'windows':trace}

def run_suite(s):
    exact(s, {'schema','policy','scenarios'}, 'suite')
    if s['schema']!='recovery-1': raise ValueError('unsupported schema')
    validate_recovery(s['policy']); results=[]; names=set()
    if not isinstance(s['scenarios'], list) or not s['scenarios']: raise ValueError('scenarios required')
    for sc in s['scenarios']:
        exact(sc, {'name','windows','expected_state'}, 'scenario')
        if not isinstance(sc['name'],str) or not sc['name'].strip() or sc['name'] in names: raise ValueError('invalid name')
        names.add(sc['name'])
        result=replay(s['policy'],sc['windows'])
        results.append({'name':sc['name'],'expected_state':sc['expected_state'],**result,'matches_expected':result['state']==sc['expected_state']})
    return {'schema':s['schema'],'input_sha256':hashlib.sha256(json.dumps(s,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest(),
            'scenarios':results,'summary':{'total':len(results),'mismatches':sum(not x['matches_expected'] for x in results)}}

if __name__=='__main__':
    try:
        if len(sys.argv)!=2: raise ValueError('usage: python recovery_replay.py suite.json')
        result=run_suite(json.loads(Path(sys.argv[1]).read_text(),object_pairs_hook=unique_keys,parse_constant=reject_constant))
        print(json.dumps(result,sort_keys=True,indent=2)); sys.exit(int(result['summary']['mismatches']>0))
    except (ValueError,TypeError,OSError,OverflowError) as e:
        print(f'Invalid suite: {e}',file=sys.stderr); sys.exit(2)
