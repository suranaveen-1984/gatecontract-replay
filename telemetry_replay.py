"""Offline, synthetic telemetry-quality contract replay; never controls a deployment."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from gatelab import number, count, unique_keys, reject_constant

METRICS = {'success_pct', 'error_5xx_pct', 'p95_ms', 'p99_ms'}
STATUSES = {'ok', 'missing', 'timeout', 'error'}
HEALTH = {'healthy', 'unhealthy', 'unknown'}
POLICY_KEYS = {'routes', 'warmup_windows', 'healthy_windows', 'minimum_requests',
               'minimum_baseline_requests', 'max_5xx_pct', 'min_success_pct', 'max_p95_ms', 'max_p99_ms'}


def exact(obj, keys, label):
    if not isinstance(obj, dict) or set(obj) != keys:
        raise ValueError(f'{label}: expected keys {sorted(keys)}')


def validate_policy(p):
    exact(p, POLICY_KEYS, 'policy')
    routes = p['routes']
    if not isinstance(routes, list) or not routes or any(not isinstance(r, str) or not r.strip() for r in routes) or len(set(routes)) != len(routes):
        raise ValueError('routes must be unique nonempty strings')
    for name in ('warmup_windows', 'healthy_windows', 'minimum_requests', 'minimum_baseline_requests'):
        if not count(p[name]) or (name != 'warmup_windows' and p[name] == 0):
            raise ValueError(f'invalid {name}')
    for name in ('max_5xx_pct', 'min_success_pct', 'max_p95_ms', 'max_p99_ms'):
        if not number(p[name]) or p[name] < 0 or (name.endswith('_pct') and p[name] > 100):
            raise ValueError(f'invalid {name}')
    if p['max_p95_ms'] > p['max_p99_ms']:
        raise ValueError('p95 limit must not exceed p99 limit')


def validate_signal(s, candidate):
    exact(s, {'attempts', 'requests', 'metrics'} if candidate else {'attempts', 'requests'}, 'signal')
    attempts = s['attempts']
    if not isinstance(attempts, list) or not attempts or any(not isinstance(x, str) or x not in STATUSES for x in attempts):
        raise ValueError('attempts must be a nonempty list of recorded query results')
    if 'ok' in attempts[:-1]:
        raise ValueError('successful attempt must end the attempt list')
    if not count(s['requests']) or (attempts[-1] != 'ok' and s['requests'] != 0):
        raise ValueError('invalid request count for query status')
    if candidate:
        metrics = s['metrics']
        if not isinstance(metrics, dict) or set(metrics) - METRICS or (attempts[-1] != 'ok' and metrics):
            raise ValueError('invalid candidate metrics for query status')
        for key, val in metrics.items():
            if val is not None and (not number(val) or val < 0 or (key.endswith('_pct') and val > 100)):
                raise ValueError(f'invalid metric {key}')
        if all(metrics.get(k) is not None for k in ('p95_ms', 'p99_ms')) and metrics['p95_ms'] > metrics['p99_ms']:
            raise ValueError('p95 cannot exceed p99 for the same observation')


def assess_route(p, route):
    exact(route, {'baseline', 'canary'}, 'route')
    b, c = route['baseline'], route['canary']
    validate_signal(b, False)
    validate_signal(c, True)
    b_ok, c_ok = b['attempts'][-1] == 'ok', c['attempts'][-1] == 'ok'
    m = c['metrics']
    # Confirmed bad numeric observations can outweigh unavailable baseline evidence.
    # Low-volume observations do not establish a reliable ratio or percentile.
    limits = {'success_pct': ('min_success_pct', lambda x, y: x < y),
              'error_5xx_pct': ('max_5xx_pct', lambda x, y: x > y),
              'p95_ms': ('max_p95_ms', lambda x, y: x > y),
              'p99_ms': ('max_p99_ms', lambda x, y: x > y)}
    failures = [metric for metric, (limit, cmp) in sorted(limits.items())
                if c_ok and c['requests'] >= p['minimum_requests'] and m.get(metric) is not None and cmp(m[metric], p[limit])]
    if failures:
        return {'outcome':'fail', 'reason':'confirmed_threshold_violation', 'violations':failures}
    if not c_ok:
        reason = 'canary_only_telemetry_gap' if b_ok else 'shared_telemetry_gap'
    elif not b_ok:
        reason = 'baseline_telemetry_gap'
    elif c['requests'] < p['minimum_requests'] or b['requests'] < p['minimum_baseline_requests']:
        reason = 'insufficient_traffic'
    elif any(m.get(key) is None for key in METRICS):
        reason = 'incomplete_metrics'
    else:
        return {'outcome':'pass', 'reason':'complete_healthy_window', 'violations':[]}
    return {'outcome':'inconclusive', 'reason':reason, 'violations':[]}


def replay(policy, windows):
    validate_policy(policy)
    if not isinstance(windows, list) or not windows:
        raise ValueError('windows must be a nonempty list')
    streak, records = 0, []
    terminal = None
    for i, window in enumerate(windows, 1):
        exact(window, {'index', 'complete', 'health', 'routes'}, 'window')
        if type(window['index']) is not int or window['index'] != i or type(window['complete']) is not bool or window['health'] not in HEALTH:
            raise ValueError('windows must be contiguous; complete and health must be explicit')
        exact(window['routes'], set(policy['routes']), 'window routes')
        evaluated = {r: assess_route(policy, o) for r, o in sorted(window['routes'].items())}
        reasons = []
        if terminal is not None:
            decision, reasons = 'not_evaluated', ['earlier_terminal_result']
        elif window['health'] == 'unhealthy':
            decision, reasons = 'fail', ['independent_health_failure']
        elif not window['complete']:
            decision, reasons = 'inconclusive', ['partial_window']
        elif i <= policy['warmup_windows']:
            decision, reasons = 'inconclusive', ['warmup_window']
        elif any(x['outcome'] == 'fail' for x in evaluated.values()):
            decision, reasons = 'fail', ['confirmed_route_threshold_violation']
        elif window['health'] != 'healthy' or any(x['outcome'] != 'pass' for x in evaluated.values()):
            decision, reasons = 'inconclusive', ['insufficient_health_or_telemetry_evidence']
        else:
            streak += 1
            decision = 'pass' if streak >= policy['healthy_windows'] else 'inconclusive'
            reasons = ['required_consecutive_windows_met' if decision == 'pass' else 'awaiting_consecutive_windows']
        if decision == 'inconclusive' and reasons != ['awaiting_consecutive_windows']:
            streak = 0
        if decision in ('fail', 'pass'):
            terminal = decision
        records.append({'index':i,'outcome':decision,'reason':reasons[0],'healthy_streak':streak,
                        'route_observations':evaluated,'route_metrics_used':decision!='not_evaluated' and window['complete'] and i>policy['warmup_windows'] and window['health']!='unhealthy'})
    return {'outcome':terminal or 'inconclusive','windows':records}


def run_suite(suite):
    exact(suite, {'schema', 'baseline_policy', 'candidate_policy', 'scenarios'}, 'suite')
    if suite['schema'] != 'telemetry-replay-1':
        raise ValueError('unsupported schema')
    old, new = suite['baseline_policy'], suite['candidate_policy']
    validate_policy(old); validate_policy(new)
    if set(old['routes']) != set(new['routes']):
        raise ValueError('policies must use identical routes')
    scenarios = suite['scenarios']
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError('scenarios must be nonempty')
    records, names = [], set()
    for s in scenarios:
        exact(s, {'name','windows','expected'}, 'scenario')
        name = s['name']
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError('scenario names must be nonempty and unique')
        names.add(name)
        exact(s['expected'], {'baseline','candidate'}, 'expected')
        if any(v not in ('pass','fail','inconclusive') for v in s['expected'].values()):
            raise ValueError('invalid expected outcome')
        a, b = replay(old, s['windows']), replay(new, s['windows'])
        records.append({'name':name,'baseline':a,'candidate':b,'expected':s['expected'],
                        'changed':a['outcome']!=b['outcome'],'matches_expected':a['outcome']==s['expected']['baseline'] and b['outcome']==s['expected']['candidate']})
    canonical = json.dumps(suite, sort_keys=True, separators=(',',':'), allow_nan=False)
    return {'schema':suite['schema'],'input_sha256':hashlib.sha256(canonical.encode()).hexdigest(),
            'scenarios':records,'summary':{'total':len(records),'changed':sum(r['changed'] for r in records),
                                         'mismatches':sum(not r['matches_expected'] for r in records)}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', type=Path)
    args = parser.parse_args(argv)
    try:
        report = run_suite(json.loads(args.suite.read_text(), object_pairs_hook=unique_keys, parse_constant=reject_constant))
    except (ValueError, TypeError, OSError, OverflowError) as exc:
        print(f'Invalid suite: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    return int(report['summary']['mismatches'] > 0)


if __name__ == '__main__':
    sys.exit(main())
