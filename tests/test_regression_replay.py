import copy
import json
from pathlib import Path
import unittest
from regression_replay import assess, replay, run_suite

ROOT=Path(__file__).resolve().parents[1]

def suite(): return json.loads((ROOT/'examples/regression-suite.json').read_text())

class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.s=suite(); self.p=self.s['candidate_policy']; self.r=run_suite(self.s)
        self.by={x['name']:x['candidate'] for x in self.r['scenarios']}
    def test_labeled_suite(self):
        self.assertEqual(self.r['summary'],{'total':12,'changed':6,'mismatches':0})
    def test_isolated_spike_and_persistent_regression(self):
        a=self.by['isolated post-warmup spike']; b=self.by['persistent same-route regression']
        self.assertEqual([w['outcome'] for w in a['windows']],['inconclusive','inconclusive','inconclusive','pass'])
        self.assertEqual(b['windows'][-1]['reason'],'budget_exceeded_and_consecutive_regression')
    def test_shared_degradation_does_not_count(self):
        a=self.by['shared upstream degradation then recovery']['windows'][1]
        self.assertEqual(a['route_observations']['search']['metrics']['error_5xx_pct']['state'],'shared_adverse')
        self.assertEqual(a['failure_counts']['search'],0)
    def test_failure_tracking_is_per_route(self):
        a=self.by['alternating endpoint spikes']['windows'][2]
        self.assertEqual(a['failure_counts'],{'home':1,'search':1})
        self.assertEqual(a['failure_streaks'],{'home':1,'search':0})
    def test_exhausted_budget_is_hold_not_pass(self):
        a=self.by['budget exhausted without persistence']
        self.assertEqual(a['outcome'],'inconclusive')
        self.assertEqual(a['windows'][-1]['reason'],'exhausted_budget_without_persistence')
    def test_missing_or_partial_breaks_consecutiveness(self):
        for name in ('telemetry gap breaks failure streak','partial window breaks streak'):
            w=self.by[name]['windows']; self.assertEqual(w[2]['failure_streaks']['search'],0)
            self.assertEqual(w[3]['failure_streaks']['search'],1)
    def test_relative_comparison_uses_units(self):
        m=self.by['relative latency regression inside absolute ceiling']['windows'][1]['route_observations']['search']['metrics']['p95_ms']
        self.assertEqual(m,{'state':'regression','degradation':'40','unit':'ms'})
    def test_warmup_health_override_configurable(self):
        sc=next(x for x in self.s['scenarios'] if x['name']=='independent adverse health during warmup')
        self.assertEqual(replay(self.p,sc['windows'])['outcome'],'fail')
        self.assertEqual(replay(dict(self.p,health_failure_during_warmup=False),sc['windows'])['outcome'],'inconclusive')
    def test_low_volume_and_missing_baseline_no_adverse_count(self):
        for name in ('only low-traffic route reports errors','baseline missing'):
            w=self.by[name]['windows'][-1]; self.assertEqual(w['failure_counts']['search'],0)
    def test_invalid_input_and_determinism(self):
        self.assertEqual(self.r,run_suite(self.s))
        q=copy.deepcopy(self.s); q['candidate_policy']['max_degradation']['p95_ms']=-1
        with self.assertRaises(ValueError): run_suite(q)
        q=copy.deepcopy(self.s); q['scenarios'][0]['windows'][0]['routes']['search']['baseline']['metrics']['success_pct']=101
        with self.assertRaises(ValueError): run_suite(q)
