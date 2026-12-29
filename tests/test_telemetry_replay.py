import copy
import json
from pathlib import Path
import unittest

from telemetry_replay import replay, run_suite

ROOT = Path(__file__).resolve().parents[1]


def suite():
    return json.loads((ROOT/'examples/telemetry-suite.json').read_text())


class TelemetryReplayTests(unittest.TestCase):
    def test_expected_scenario_results(self):
        r = run_suite(suite())
        self.assertEqual(r['summary'], {'total':12, 'changed':4, 'mismatches':0})

    def test_missing_vs_shared(self):
        r = run_suite(suite())['scenarios']
        by_name = {s['name']:s for s in r}
        a = by_name['canary gap']['candidate']['windows'][1]['route_observations']['search']
        b = by_name['shared gap']['candidate']['windows'][1]['route_observations']['search']
        self.assertEqual(a['reason'], 'canary_only_telemetry_gap')
        self.assertEqual(b['reason'], 'shared_telemetry_gap')

    def test_endpoint_degradation_not_averaged(self):
        r = next(s for s in run_suite(suite())['scenarios'] if s['name']=='one route degraded')
        window = r['candidate']['windows'][1]
        self.assertEqual(window['route_observations']['search']['outcome'], 'fail')
        self.assertEqual(window['route_observations']['home']['outcome'], 'pass')
        self.assertEqual(window['outcome'], 'fail')

    def test_consecutive_windows_reset_on_gap(self):
        r = next(s for s in run_suite(suite())['scenarios'] if s['name']=='gap resets streak')
        self.assertEqual([x['healthy_streak'] for x in r['candidate']['windows']], [0,1,0,1])

    def test_retry_record_and_independent_health(self):
        r = {s['name']:s for s in run_suite(suite())['scenarios']}
        self.assertEqual(r['retry recovery']['candidate']['outcome'], 'pass')
        self.assertEqual(r['health failure during warmup']['candidate']['windows'][0]['reason'], 'independent_health_failure')

    def test_no_pass_on_low_traffic_or_partial(self):
        r = {s['name']:s for s in run_suite(suite())['scenarios']}
        self.assertEqual(r['quiet route']['candidate']['windows'][1]['route_observations']['search']['reason'], 'insufficient_traffic')
        self.assertEqual(r['partial window']['candidate']['windows'][1]['reason'], 'partial_window')

    def test_invalid_records(self):
        s = suite(); p = s['candidate_policy']; w = s['scenarios'][0]['windows']
        for bad in ({'index':3}, {'health':'maybe'}, {'complete':1}):
            x = copy.deepcopy(w); x[0].update(bad)
            with self.assertRaises(ValueError): replay(p,x)
        x=copy.deepcopy(w); x[0]['routes']['search']['canary']['metrics']['p95_ms']=999
        with self.assertRaises(ValueError): replay(p,x)
        x=copy.deepcopy(w); x[-1]['routes']['search']['canary']['attempts']=['ok','timeout']
        with self.assertRaises(ValueError): replay(p,x)

    def test_positive_threshold_failure_with_baseline_gap(self):
        r = next(s for s in run_suite(suite())['scenarios'] if s['name']=='positive failure during baseline gap')
        self.assertEqual(r['candidate']['outcome'],'fail')

    def test_report_deterministic(self):
        self.assertEqual(run_suite(suite()), run_suite(suite()))
