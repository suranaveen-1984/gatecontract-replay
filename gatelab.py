"""Offline release-gate contract experiments over synthetic numeric samples."""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path


def number(value):
    return (type(value) is int or (type(value) is float and math.isfinite(value)))


def count(value):
    return type(value) is int and value >= 0


def evaluate(policy, samples):
    if not isinstance(policy, dict) or not isinstance(samples, list):
        raise ValueError('policy must be an object and samples must be an array')
    required = {'direction', 'threshold', 'minimum_samples', 'maximum_failures'}
    if set(policy) != required:
        raise ValueError('policy keys must be exactly: ' + ', '.join(sorted(required)))
    direction, threshold = policy['direction'], policy['threshold']
    minimum, maximum = policy['minimum_samples'], policy['maximum_failures']
    if direction not in ('at_least', 'at_most') or not number(threshold):
        raise ValueError('invalid direction or threshold')
    if not count(minimum) or minimum == 0 or not count(maximum) or maximum >= minimum:
        raise ValueError('minimum_samples must be positive and maximum_failures < minimum_samples')
    results = []
    for sample in samples:
        if sample is None:
            results.append('missing')
        elif not number(sample):
            raise ValueError('samples must be finite numbers or null')
        else:
            passed = sample >= threshold if direction == 'at_least' else sample <= threshold
            results.append('pass' if passed else 'fail')
    observed = results.count('pass') + results.count('fail')
    failures = results.count('fail')
    missing = results.count('missing')
    # An observed excessive failure count takes precedence over insufficient data.
    if failures > maximum:
        outcome, reason = 'fail', 'failure budget exceeded'
    elif observed < minimum or missing:
        outcome, reason = 'inconclusive', 'insufficient or missing observations'
    else:
        outcome, reason = 'pass', 'minimum observations met within failure budget'
    return {'outcome': outcome, 'reason': reason, 'observed': observed,
            'failures': failures, 'missing': missing, 'sample_results': results}


def run_suite(suite):
    if isinstance(suite, dict) and 'version' in suite:
        return run_v2(suite)
    if not isinstance(suite, dict) or set(suite) != {'baseline', 'candidate', 'scenarios'}:
        raise ValueError('suite requires baseline, candidate and scenarios')
    scenarios = suite['scenarios']
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError('scenarios must be a nonempty array')
    records, seen = [], set()
    for scenario in scenarios:
        if not isinstance(scenario, dict) or set(scenario) != {'name', 'samples', 'expected'}:
            raise ValueError('each scenario requires name, samples and expected')
        name, expected = scenario['name'], scenario['expected']
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError('scenario names must be nonempty and unique')
        if expected not in ('pass', 'fail', 'inconclusive'):
            raise ValueError('invalid expected outcome')
        seen.add(name)
        baseline = evaluate(suite['baseline'], scenario['samples'])
        candidate = evaluate(suite['candidate'], scenario['samples'])
        records.append({'name': name, 'expected': expected, 'baseline': baseline,
                        'candidate': candidate, 'changed': baseline['outcome'] != candidate['outcome'],
                        'matches_expected': candidate['outcome'] == expected})
    return {'scenarios': records, 'summary': {'total': len(records),
            'changed': sum(r['changed'] for r in records),
            'mismatches': sum(not r['matches_expected'] for r in records)}}


OUTCOMES = ('pass', 'fail', 'inconclusive')


def evaluate_gate(policies, measurements):
    """Compare a conjunctive group of named metrics; fail takes priority over unknown."""
    if not isinstance(policies, dict) or not policies:
        raise ValueError('metrics must be a nonempty mapping')
    if not isinstance(measurements, dict) or set(measurements) - set(policies):
        raise ValueError('measurements must be a mapping containing only declared metrics')
    if any(not isinstance(name, str) or not name.strip() for name in policies):
        raise ValueError('metric names must be nonempty strings')
    metrics = {name: evaluate(policy, measurements.get(name, []))
               for name, policy in sorted(policies.items())}
    outcomes = {name: result['outcome'] for name, result in metrics.items()}
    aggregate = ('fail' if 'fail' in outcomes.values() else
                 'inconclusive' if 'inconclusive' in outcomes.values() else 'pass')
    return {'outcome': aggregate, 'metrics': metrics}


def validate_expected(expected, names):
    if not isinstance(expected, dict) or set(expected) != {'baseline', 'candidate'}:
        raise ValueError('expected requires baseline and candidate labels')
    for arm in ('baseline', 'candidate'):
        label = expected[arm]
        if (not isinstance(label, dict) or set(label) != {'outcome', 'metrics'}
                or label['outcome'] not in OUTCOMES or not isinstance(label['metrics'], dict)
                or set(label['metrics']) != names or any(v not in OUTCOMES for v in label['metrics'].values())):
            raise ValueError('expected labels require aggregate outcome and every declared metric outcome')


def transition(before, after):
    if before == after:
        return 'unchanged'
    return before + '_to_' + after


def run_v2(suite):
    if set(suite) != {'version', 'baseline', 'candidate', 'scenarios'} or type(suite['version']) is not int or suite['version'] != 2:
        raise ValueError('unsupported suite version or keys')
    before, after = suite['baseline'], suite['candidate']
    if not isinstance(before, dict) or not isinstance(after, dict) or not before or set(before) != set(after):
        raise ValueError('v2 requires the same nonempty metric set in both policies')
    evaluate_gate(before, {})
    evaluate_gate(after, {})
    if not isinstance(suite['scenarios'], list) or not suite['scenarios']:
        raise ValueError('scenarios must be a nonempty array')
    records, seen = [], set()
    coverage = {arm: {name: set() for name in sorted(before)} for arm in ('baseline', 'candidate')}
    for s in suite['scenarios']:
        if not isinstance(s, dict) or set(s) != {'name', 'samples', 'expected'}:
            raise ValueError('each scenario requires name, samples and expected')
        name = s['name']
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError('scenario names must be nonempty and unique')
        seen.add(name)
        validate_expected(s['expected'], set(before))
        old, new = evaluate_gate(before, s['samples']), evaluate_gate(after, s['samples'])
        changes = {m: transition(old['metrics'][m]['outcome'], new['metrics'][m]['outcome'])
                   for m in sorted(before) if old['metrics'][m]['outcome'] != new['metrics'][m]['outcome']}
        differences = []
        for arm, actual in (('baseline', old), ('candidate', new)):
            expected = s['expected'][arm]
            if expected['outcome'] != actual['outcome']:
                differences.append({'arm':arm, 'metric':None, 'expected':expected['outcome'], 'actual':actual['outcome']})
            for metric, result in actual['metrics'].items():
                coverage[arm][metric].add(result['outcome'])
                if expected['metrics'][metric] != result['outcome']:
                    differences.append({'arm':arm, 'metric':metric, 'expected':expected['metrics'][metric], 'actual':result['outcome']})
        records.append({'name':name, 'baseline':old, 'candidate':new,
                        'transition':transition(old['outcome'], new['outcome']),
                        'metric_transitions':changes,
                        'masked_change':bool(changes) and old['outcome'] == new['outcome'],
                        'mismatches':differences, 'expected':s['expected']})
    uncovered = {arm: {m: [x for x in OUTCOMES if x not in values] for m, values in group.items()}
                 for arm, group in coverage.items()}
    canonical = json.dumps(suite, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    return {'version':2, 'input_sha256':hashlib.sha256(canonical.encode('utf-8')).hexdigest(),
            'scenarios':records, 'unobserved_metric_outcomes':uncovered,
            'summary':{'total':len(records), 'changed':sum(r['transition'] != 'unchanged' for r in records),
                       'masked_changes':sum(r['masked_change'] for r in records),
                       'mismatches':sum(bool(r['mismatches']) for r in records)}}


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: ' + key)
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError('non-finite JSON value: ' + value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', type=Path, help='Local JSON experiment suite')
    args = parser.parse_args(argv)
    try:
        report = run_suite(json.loads(args.suite.read_text(encoding='utf-8'),
                                     object_pairs_hook=unique_keys, parse_constant=reject_constant))
    except (ValueError, OSError, UnicodeError, OverflowError) as exc:
        print(f'Invalid suite: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return int(report['summary']['mismatches'] > 0)


if __name__ == '__main__':
    sys.exit(main())
