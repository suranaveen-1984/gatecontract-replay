import copy
import json
from pathlib import Path
import unittest
from recovery_replay import replay, run_suite

ROOT=Path(__file__).resolve().parents[1]

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.s=json.loads((ROOT/'examples/recovery-suite.json').read_text())
        self.p=self.s['policy']
        self.r=run_suite(self.s)
        self.by={x['name']:x for x in self.r['scenarios']}
    def scenario(self,name):
        return copy.deepcopy(next(x['windows'] for x in self.s['scenarios'] if x['name']==name))
    def test_labeled_suite(self):
        self.assertEqual(self.r['summary'],{'total':22,'mismatches':0})
        self.assertEqual(self.r,run_suite(self.s))
    def test_warmup_and_per_endpoint_budget(self):
        a=self.by['flapping exceeds cumulative budget']['windows']
        self.assertEqual([w['failure_counts']['search'] for w in a],[0,1,1,2,2,2])
        self.assertTrue(all(w['failure_counts']['home']==0 for w in a))
        self.assertEqual(self.by['startup grace then clean']['windows'][0]['reason'],'warmup_grace')
    def test_automatic_resume_and_hold_deadline(self):
        a=self.by['brief telemetry gap auto-resumes']['windows']
        self.assertEqual([w['state'] for w in a],['observing','holding','holding','pass'])
        b=self.by['hold expires before late healthy data']['windows']
        self.assertEqual(b[6]['reason'],'hold_deadline_reached')
        self.assertFalse(b[6]['used_for_metrics'])
        self.assertEqual(b[6]['hold_elapsed_seconds'],300)
        self.assertEqual(b[2]['telemetry_context']['search'],{'baseline':'missing','canary':'missing'})
    def test_retry_limit_can_preempt_deadline(self):
        p=dict(self.p,hold_slots=20,max_automatic_rechecks=1)
        w=self.scenario('brief telemetry gap auto-resumes')
        r=replay(p,w)
        self.assertEqual(r['windows'][-1]['reason'],'automatic_recheck_cap_reached')
        self.assertEqual(r['state'],'escalated')
    def test_reanalysis_is_fresh_and_confirmation_explicit(self):
        a=self.by['explicit reanalysis and confirmation']['windows']
        self.assertFalse(a[3]['used_for_metrics'])
        self.assertEqual(a[5]['state'],'awaiting_confirmation')
        self.assertEqual(a[6]['action_result'],'recorded')
        self.assertEqual(self.by['early confirmation rejected']['windows'][4]['action_result'],'rejected_confirmation')
        self.assertEqual(self.by['stale confirmation rejected']['windows'][-1]['action_result'],'rejected_confirmation')
    def test_runtime_health_and_startup_grace(self):
        a=self.by['green metrics cannot mask runtime failure']['windows']
        self.assertEqual(a[1]['state'],'runtime_blocked')
        self.assertFalse(a[1]['used_for_metrics'])
        self.assertEqual(self.by['readiness grace expired']['windows'][1]['reason'],'readiness_grace_expired')
        self.assertEqual(self.by['unknown fresh runtime health blocks promotion']['windows'][-1]['effective_health'],'unknown')
    def test_actions_do_not_bypass_runtime_or_evidence(self):
        self.assertEqual(self.by['same author reviewer rejected after degradation']['windows'][2]['action_result'],'rejected_override_requirements')
        self.assertEqual(self.by['undocumented override rejected']['windows'][2]['action_result'],'rejected_override_requirements')
        self.assertEqual(self.by['documented independent override only records review']['windows'][2]['action_result'],'recorded_review_only')
        self.assertEqual(self.by['manual retry cap prevents blind reruns']['windows'][5]['action_result'],'rejected_reanalysis')
        self.assertEqual(self.by['manual retry retains failure counts']['windows'][4]['failure_counts']['search'],2)
    def test_stale_observation_never_scored(self):
        a=self.by['stale sample cannot be scored']['windows']
        self.assertFalse(a[2]['used_for_metrics'])
        self.assertEqual(a[2]['healthy_streak'],0)
        self.assertEqual(self.by['stale confirmation rejected']['state'],'holding')
    def test_owner_actions_not_metric_failure(self):
        for name in ('owner rollback logged separately','owner abort logged separately'):
            self.assertEqual(self.by[name]['outcome'],'inconclusive')
    def test_input_validation(self):
        w=self.scenario('brief telemetry gap auto-resumes')
        w[1]['sample_index']=99
        with self.assertRaises(ValueError): replay(self.p,w)
        with self.assertRaises(ValueError): replay(dict(self.p,hold_slots=0), self.scenario('brief telemetry gap auto-resumes'))
