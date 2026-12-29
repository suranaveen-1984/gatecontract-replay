import copy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from gatelab import evaluate, evaluate_gate, run_suite, unique_keys

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    return json.loads((ROOT / 'examples/multi-metric-suite.json').read_text())


class MultiMetricTests(unittest.TestCase):
    def test_labeled_corpus(self):
        r = run_suite(fixture())
        self.assertEqual(r['summary'], {'total':12, 'changed':3, 'masked_changes':2, 'mismatches':0})
        self.assertEqual([x['name'] for x in r['scenarios'] if x['masked_change']],
                         ['masked latency change', 'masked success rate change'])
        self.assertTrue(all(not x for arm in r['unobserved_metric_outcomes'].values() for x in arm.values()))

    def test_label_regression_even_if_aggregate_unchanged(self):
        suite = fixture()
        suite['candidate']['latency_ms']['threshold'] = 200
        r = run_suite(suite)
        masked = next(s for s in r['scenarios'] if s['name'] == 'masked latency change')
        self.assertEqual(masked['transition'], 'unchanged')
        self.assertEqual(masked['mismatches'], [{'arm':'candidate','metric':'latency_ms','expected':'fail','actual':'pass'}])

    def test_explicit_unknown_vs_absent(self):
        p = fixture()['candidate']
        self.assertEqual(evaluate_gate(p, {})['outcome'], 'inconclusive')
        with self.assertRaises(ValueError):
            evaluate_gate(p, {'unexpected': []})
        with self.assertRaises(ValueError):
            evaluate_gate(p, {'latency_ms': None})

    def test_same_metrics_and_labels(self):
        s = fixture()
        del s['candidate']['success_pct']
        with self.assertRaises(ValueError):
            run_suite(s)
        s = fixture()
        del s['scenarios'][0]['expected']['candidate']['metrics']['success_pct']
        with self.assertRaises(ValueError):
            run_suite(s)

    def test_digest_stable_and_sensitive(self):
        suite = fixture()
        first = run_suite(suite)['input_sha256']
        self.assertEqual(first, run_suite(dict(reversed(list(suite.items()))))['input_sha256'])
        suite['candidate']['latency_ms']['threshold'] = 179
        self.assertNotEqual(first, run_suite(suite)['input_sha256'])

    def test_exhaustive_small_domain_against_reference(self):
        # Independent direct mathematical specification, not a controller emulator.
        cases = 0
        for direction, minimum, count_max in product(('at_least','at_most'), (1,2,3), (0,1,2)):
            if count_max >= minimum:
                continue
            policy = {'direction':direction,'threshold':1,'minimum_samples':minimum,'maximum_failures':count_max}
            for length in range(5):
                for samples in product((None,0,1,2), repeat=length):
                    present = [n for n in samples if n is not None]
                    bad = sum(n < 1 if direction == 'at_least' else n > 1 for n in present)
                    expected = 'fail' if bad > count_max else 'pass' if len(present) == length and length >= minimum else 'inconclusive'
                    self.assertEqual(evaluate(policy, list(samples))['outcome'], expected)
                    cases += 1
        self.assertEqual(cases, 4092)

    def test_three_valued_aggregation(self):
        p = {x:{'direction':'at_most','threshold':1,'minimum_samples':1,'maximum_failures':0} for x in ('a','b','c')}
        for values in product(([0],[2],[]), repeat=3):
            self.assertEqual(evaluate_gate(p, dict(zip(p, values)))['outcome'],
                             'fail' if [2] in values else 'inconclusive' if [] in values else 'pass')

    def test_cli_invalid_and_mismatch(self):
        for payload, code in [(' {"version":2,"version":2}', 2), ('{"value":NaN}',2),
                              (json.dumps(dict(fixture(),version=3)),2)]:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)/'suite.json'
                path.write_text(payload)
                self.assertEqual(subprocess.run([sys.executable, str(ROOT/'gatelab.py'),str(path)], capture_output=True).returncode,code)
        s = fixture()
        s['scenarios'][0]['expected']['candidate']['outcome'] = 'fail'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'suite.json'
            path.write_text(json.dumps(s))
            self.assertEqual(subprocess.run([sys.executable,str(ROOT/'gatelab.py'),str(path)],capture_output=True).returncode,1)
