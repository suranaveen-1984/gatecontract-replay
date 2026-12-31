import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from argo_template import compare, evaluate, parse_template, read

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / 'examples' / 'argo-template'


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.base = read(FIX / 'baseline.json')
        self.candidate = read(FIX / 'candidate.json')
        self.samples = read(FIX / 'observations.json')

    def test_tightened_failure_budget(self):
        report = compare(self.base, self.candidate, self.samples)
        self.assertEqual(report['baseline']['phase'], 'Successful')
        self.assertEqual(report['candidate']['phase'], 'Failed')
        self.assertEqual(report['changed_windows'], [1, 2, 3, 4])
        self.assertFalse(report['candidate']['trace'][-1]['evaluated'])

    def test_identity(self):
        self.assertTrue(compare(self.base, self.base, self.samples)['unchanged'])

    def test_inconclusive_and_provider_error(self):
        report = evaluate(self.base, [{'status':'error'}, {'status':'ok','result':[.97]}])
        self.assertEqual([x['measurement'] for x in report['trace']], ['Error', 'Inconclusive'])
        self.assertEqual(report['trace'][-1]['count'], 1)

    def test_unsupported_fields(self):
        for key, value in [('initialDelay','1m'), ('dryRun', True), ('failureLimit', True)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                doc = copy.deepcopy(self.base)
                doc['spec']['metrics'][0][key] = value
                parse_template(doc)

    def test_invalid_vector(self):
        for value in ([], [1,2], [True], [float('nan')], ['1']):
            with self.subTest(value=value), self.assertRaises(ValueError):
                evaluate(self.base, [{'status':'ok','result':value}])

    def test_unknown_expression(self):
        self.base['spec']['metrics'][0]['successCondition'] = 'len(result) == 0'
        with self.assertRaises(ValueError):
            parse_template(self.base)

    def test_overlapping_conditions(self):
        self.base['spec']['metrics'][0]['failureCondition'] = 'result[0] >= 0.9'
        with self.assertRaises(ValueError):
            evaluate(self.base, self.samples[1:])

    def test_different_query(self):
        self.candidate['spec']['metrics'][0]['provider']['prometheus']['query'] = 'different'
        with self.assertRaises(ValueError):
            compare(self.base, self.candidate, self.samples)

    def test_cli_exit_codes(self):
        cmd = [sys.executable, str(ROOT/'argo_template.py'), str(FIX/'baseline.json')]
        for name, status in [('baseline.json',0), ('candidate.json',1), ('observations.json',2)]:
            with self.subTest(name=name):
                run = subprocess.run(cmd+[str(FIX/name), str(FIX/'observations.json')], capture_output=True)
                self.assertEqual(run.returncode, status, run.stderr)
