"""Offline comparison of a restricted Argo v1.8.3 AnalysisTemplate subset."""
import argparse
import json
import math
import operator
import re
import sys
from pathlib import Path

from argo_reference import replay, validate
from gatelab import unique_keys, reject_constant

LIMITS = {'failureLimit': 'failure_limit',
          'inconclusiveLimit': 'inconclusive_limit',
          'consecutiveErrorLimit': 'consecutive_error_limit',
          'consecutiveSuccessLimit': 'consecutive_success_limit', 'count': 'count'}
OPS = {'<': operator.lt, '<=': operator.le, '>': operator.gt,
       '>=': operator.ge, '==': operator.eq, '!=': operator.ne}
CONDITION = re.compile(r'result\[0\]\s*(<=|>=|==|!=|<|>)\s*(-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)')
INTERVAL = re.compile(r'[1-9][0-9]*(?:s|m|h)')


def fields(obj, required, allowed, label):
    if not isinstance(obj, dict) or not required <= obj.keys() <= allowed:
        raise ValueError(f'{label}: missing or unsupported fields')


def finite(n):
    return type(n) in (float, int) and math.isfinite(n)


def predicate(expr):
    if not isinstance(expr, str) or not (m := CONDITION.fullmatch(expr.strip())):
        raise ValueError('supported condition: result[0] <comparison> finite number')
    value = float(m[2])
    if not finite(value):
        raise ValueError('nonfinite threshold')
    return OPS[m[1]], value


def parse_template(doc):
    fields(doc, {'apiVersion', 'kind', 'metadata', 'spec'},
           {'apiVersion', 'kind', 'metadata', 'spec'}, 'template')
    if doc['apiVersion'] != 'argoproj.io/v1alpha1' or doc['kind'] not in ('AnalysisTemplate', 'ClusterAnalysisTemplate'):
        raise ValueError('expected Argo AnalysisTemplate or ClusterAnalysisTemplate')
    fields(doc['metadata'], {'name'}, {'name', 'namespace', 'labels', 'annotations'}, 'metadata')
    if not isinstance(doc['metadata']['name'], str) or not doc['metadata']['name']:
        raise ValueError('invalid template name')
    fields(doc['spec'], {'metrics'}, {'metrics'}, 'spec')
    metrics = doc['spec']['metrics']
    if not isinstance(metrics, list) or len(metrics) != 1:
        raise ValueError('exactly one metric is supported')
    m = metrics[0]
    required = {'name', 'interval', 'provider', 'successCondition', 'failureCondition'} | (set(LIMITS) - {'count'})
    fields(m, required, required | {'count'}, 'metric')
    if not isinstance(m['name'], str) or not m['name']:
        raise ValueError('invalid metric name')
    if not isinstance(m['interval'], str) or not INTERVAL.fullmatch(m['interval']):
        raise ValueError('explicit positive integer s/m/h interval required')
    fields(m['provider'], {'prometheus'}, {'prometheus'}, 'provider')
    provider = m['provider']['prometheus']
    fields(provider, {'address', 'query'}, {'address', 'query'}, 'prometheus')
    if any(not isinstance(v, str) or not v.strip() or '{{' in v or '}}' in v for v in provider.values()):
        raise ValueError('provider address/query must be resolved nonempty strings')
    policy = {target: m.get(source) for source, target in LIMITS.items()}
    if 'count' in m and m['count'] is None:
        raise ValueError('omit count instead of null')
    validate(policy)
    return m, policy, predicate(m['successCondition']), predicate(m['failureCondition'])


def evaluate(doc, observations):
    m, policy, success, failure = parse_template(doc)
    if not isinstance(observations, list) or not observations:
        raise ValueError('observations must be a nonempty array')
    phases = []
    for observation in observations:
        if observation == {'status': 'error'}:
            phases.append('Error')
            continue
        fields(observation, {'status', 'result'}, {'status', 'result'}, 'observation')
        vector = observation['result']
        if observation['status'] != 'ok' or not isinstance(vector, list) or len(vector) != 1 or not finite(vector[0]):
            raise ValueError('expected one finite numeric sample or explicit error')
        # Match the provider's float64 numeric domain.
        v = float(vector[0])
        good, bad = success[0](v, success[1]), failure[0](v, failure[1])
        if good and bad:
            raise ValueError('overlapping conditions on recorded observation')
        phases.append('Failed' if bad else 'Successful' if good else 'Inconclusive')
    return replay(policy, phases)


def compare(baseline, candidate, observations):
    a, *_ = parse_template(baseline)
    b, *_ = parse_template(candidate)
    if any(a[k] != b[k] for k in ('name', 'interval', 'provider')):
        raise ValueError('same metric, interval and provider required for shared observations')
    before, after = evaluate(baseline, observations), evaluate(candidate, observations)
    changes = [x['index'] for x, y in zip(before['trace'], after['trace'])
               if x != y]
    return {'reference': 'v1.8.3 selected metric rules',
            'baseline': before, 'candidate': after,
            'changed_windows': changes, 'unchanged': not changes}


def read(path):
    return json.loads(Path(path).read_text(), object_pairs_hook=unique_keys,
                      parse_constant=reject_constant)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline')
    parser.add_argument('candidate')
    parser.add_argument('observations')
    args = parser.parse_args()
    try:
        result = compare(read(args.baseline), read(args.candidate), read(args.observations))
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result['unchanged'] else 1
    except (ValueError, TypeError, OSError, OverflowError) as exc:
        print(f'Invalid input: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
