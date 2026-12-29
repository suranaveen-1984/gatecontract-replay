import copy
import json
from pathlib import Path
import unittest
from argo_reference import replay, run_suite
from compare_lifecycle import compare

ROOT=Path(__file__).resolve().parents[1]
def load(name):
    return json.loads((ROOT/'examples'/name).read_text())

class ArgoReferenceTests(unittest.TestCase):
    def setUp(self):
        self.s=load('argo-reference-suite.json'); self.r=run_suite(self.s)
        self.by={c['name']:c for c in self.r['cases']}
    def test_source_labeled_corpus(self):
        self.assertEqual(self.r['summary'],{'total':20,'mismatches':0})
        self.assertEqual(self.r,run_suite(self.s))
    def test_error_count_exclusion(self):
        r=self.by['errors do not consume finite count']
        self.assertEqual([w['count'] for w in r['trace']],[0,0,1])
        self.assertEqual([w['consecutive_error'] for w in r['trace']],[1,2,0])
    def test_limits_and_terminal_state(self):
        self.assertEqual(self.by['failure at limit']['phase'],'Running')
        self.assertEqual(self.by['failure above limit']['phase'],'Failed')
        self.assertFalse(self.by['terminal phase locked']['trace'][-1]['evaluated'])
    def test_count_and_consecutive_success(self):
        self.assertEqual(self.by['success-only count exhaustion']['phase'],'Failed')
        self.assertEqual(self.by['both limits count exhaustion']['phase'],'Inconclusive')
        self.assertEqual(self.by['finite count permits tolerated inconclusive']['phase'],'Successful')
    def test_validation(self):
        p=self.s['cases'][0]['policy']
        with self.assertRaises(ValueError): replay(dict(p,failure_limit=-1),[])
        with self.assertRaises(ValueError): replay(p,['Unknown'])
    def test_comparison_declared_divergences(self):
        r=compare(load('recovery-suite.json'),load('argo-lifecycle-cases.json'))
        self.assertEqual(r['summary'],{'total':10,'mismatches':0})
        c=next(x for x in r['cases'] if x['name']=='flapping exceeds cumulative budget')
        self.assertEqual((c['reference_phase'],c['recovery_state']),('Failed','holding'))
        c=next(x for x in r['cases'] if x['name']=='green metrics cannot mask runtime failure')
        self.assertEqual((c['reference_phase'],c['recovery_state']),('Successful','runtime_blocked'))
        gaps=[x for x in r['cases'] if x['name']=='brief telemetry gap auto-resumes']
        self.assertEqual([x['reference_phase'] for x in gaps],['Inconclusive','Successful'])
