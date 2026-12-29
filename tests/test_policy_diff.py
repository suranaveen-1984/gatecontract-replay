import copy
import json
from pathlib import Path
import unittest
from policy_diff import diff, patch_policy, run_suite, load_sources

ROOT=Path(__file__).resolve().parents[1]

class PolicyDiffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources=load_sources(ROOT)
        cls.suite=json.loads((ROOT/'examples/policy-diff-suite.json').read_text())
        cls.report=run_suite(cls.suite,cls.sources)
    def case(self,name):
        return next(c for c in self.sources['scenarios'] if c['name']==name)
    def row(self,variant,name):
        return next(c for c in self.report['comparisons'] if c['variant']==variant and c['scenario']==name)
    def test_complete_matrix_and_labels(self):
        self.assertEqual(self.report['summary']['comparisons'],192)
        self.assertEqual(self.report['summary']['labeled_comparisons'],21)
        self.assertEqual(self.report['summary']['mismatches'],0)
        self.assertEqual(self.report['summary']['baseline_mismatches'],[])
        self.assertEqual(self.report,run_suite(self.suite,self.sources))
    def test_identical_policy_no_diff(self):
        p=self.sources['policy']
        for c in self.sources['scenarios']:
            r=diff(p,p,c['windows'])
            self.assertEqual(r['changes'],[])
            self.assertEqual(r['baseline_policy_sha256'],r['candidate_policy_sha256'])
    def test_same_pass_different_timing(self):
        r=self.row('three_healthy_windows','same pass later with longer healthy streak')
        self.assertEqual(r['baseline']['first_pass_slot'],3)
        self.assertEqual(r['candidate']['first_pass_slot'],4)
        self.assertTrue(r['masked_decision_change'])
    def test_per_route_observations_preserved(self):
        r=self.row('stricter_route_latency','endpoint regression without final outcome change')
        x=r['changes'][0]['context_changes']['route_observations']
        self.assertEqual(x['baseline']['search']['outcome'],'pass')
        self.assertEqual(x['candidate']['search']['outcome'],'fail')
        self.assertEqual(x['baseline']['home'],x['candidate']['home'])
        self.assertTrue(r['masked_decision_change'])
    def test_same_aggregate_different_state(self):
        r=self.row('disable_manual_reanalysis','manual reanalysis alone cannot promote')
        self.assertTrue(r['masked_state_change']);self.assertFalse(r['aggregate_outcome_changed'])
    def test_patch_does_not_mutate_and_rejects_mismatch(self):
        p=self.sources['policy']; original=copy.deepcopy(p)
        q=patch_policy(p,{'regression':{'healthy_windows':3}})
        self.assertEqual(p,original); self.assertEqual(q['regression']['healthy_windows'],3)
        for patch in ({'cadence_seconds':30},{'regression':{'routes':['home']}}):
            with self.assertRaises(ValueError): diff(p,patch_policy(p,patch),self.case('startup grace then clean')['windows'])
        with self.assertRaises(ValueError):patch_policy(p,{'unknown':0})
    def test_expectations_are_enforced(self):
        s=copy.deepcopy(self.suite);s['expectations'][0]['expected']['candidate_state']='pass'
        self.assertEqual(run_suite(s,self.sources)['summary']['mismatches'],1)
