import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from gatelab import evaluate, run_suite

POLICY = {'direction': 'at_most', 'threshold': 180, 'minimum_samples': 3, 'maximum_failures': 0}
ROOT = Path(__file__).resolve().parents[1]


class GateTests(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(evaluate(POLICY, [180, 100, 120])['outcome'], 'pass')

    def test_failure(self):
        self.assertEqual(evaluate(POLICY, [181])['outcome'], 'fail')

    def test_missing(self):
        self.assertEqual(evaluate(POLICY, [100, 100, 100, None])['outcome'], 'inconclusive')

    def test_empty(self):
        self.assertEqual(evaluate(POLICY, [])['outcome'], 'inconclusive')

    def test_at_least(self):
        p = dict(POLICY, direction='at_least', threshold=95)
        self.assertEqual(evaluate(p, [95, 97, 99])['outcome'], 'pass')
        self.assertEqual(evaluate(p, [94, 97, 99])['outcome'], 'fail')

    def test_failure_budget(self):
        p = dict(POLICY, maximum_failures=1)
        self.assertEqual(evaluate(p, [181, 170, 170])['outcome'], 'pass')
        self.assertEqual(evaluate(p, [181, 182, 170])['outcome'], 'fail')

    def test_invalid(self):
        for bad in [True, '1', float('nan'), float('inf'), {}]:
            with self.subTest(bad=repr(bad)), self.assertRaises(ValueError):
                evaluate(POLICY, [bad])
        with self.assertRaises(ValueError):
            evaluate(dict(POLICY, maximum_failures=3), [])

    def test_suite_and_cli(self):
        source = ROOT / 'examples/suite.json'
        suite = json.loads(source.read_text())
        report = run_suite(suite)
        self.assertEqual(report['summary'], {'total': 6, 'changed': 2, 'mismatches': 0})
        process = subprocess.run([sys.executable, str(ROOT / 'gatelab.py'), str(source)],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(process.stdout), report)

    def test_wrong_expected_and_duplicate(self):
        suite = json.loads((ROOT / 'examples/suite.json').read_text())
        suite['scenarios'][0]['expected'] = 'fail'
        self.assertEqual(run_suite(suite)['summary']['mismatches'], 1)
        suite['scenarios'].append(copy.deepcopy(suite['scenarios'][0]))
        with self.assertRaises(ValueError):
            run_suite(suite)
