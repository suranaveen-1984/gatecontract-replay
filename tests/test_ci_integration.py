import copy
import importlib.util
from pathlib import Path
import unittest
from ci_check import verify_report, REPORTS

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('kind_smoke',ROOT/'conformance/kubernetes/kind_smoke.py')
smoke=importlib.util.module_from_spec(spec);spec.loader.exec_module(smoke)

class CIIntegrationTests(unittest.TestCase):
    def test_report_change_detected(self):
        self.assertTrue(verify_report(b'{"a":1}',b'{"a":1}'))
        self.assertFalse(verify_report(b'{"a":2}',b'{"a":1}'))
        self.assertFalse(verify_report(b'invalid',b'{}'))
        for script,fixture,report in REPORTS:
            self.assertTrue((ROOT/script).is_file())
            self.assertTrue((ROOT/report).is_file())
    def test_fixture_template_links_and_distinct_selectors(self):
        items=smoke.fixtures()['items'];rollouts=[i for i in items if i['kind']=='Rollout']
        templates={i['metadata']['name'] for i in items if i['kind']=='AnalysisTemplate'}
        self.assertEqual(len(rollouts),3);self.assertEqual(len(templates),3)
        for r in rollouts:
            self.assertIn(r['spec']['strategy']['canary']['steps'][1]['analysis']['templates'][0]['templateName'],templates)
            self.assertEqual(r['spec']['selector']['matchLabels'],r['spec']['template']['metadata']['labels'])
            self.assertEqual(r['metadata']['namespace'],smoke.NS)
    def test_smoke_requires_both_native_states(self):
        r={'spec':{'replicas':2},'status':{'phase':'Healthy','stableRS':'v2','currentPodHash':'v2','readyReplicas':2,'updatedReplicas':2}}
        a={'status':{'phase':'Successful'}}
        self.assertTrue(smoke.final_matches(r,'Healthy',a,'Successful'))
        r['status']['stableRS']='v1'
        self.assertFalse(smoke.final_matches(r,'Healthy',a,'Successful'))
        self.assertFalse(smoke.final_matches({'status':{'phase':'Degraded'}},'Degraded',{'status':{'phase':'Failed'}},'Failed'))
        self.assertTrue(smoke.final_matches({'status':{'phase':'Degraded','abort':True}},'Degraded',{'status':{'phase':'Failed'}},'Failed'))
    def test_owner_filter(self):
        owned={'metadata':{'ownerReferences':[{'kind':'Rollout','name':'gate-good','controller':True}]}}
        unrelated=copy.deepcopy(owned);unrelated['metadata']['ownerReferences'][0]['name']='other'
        self.assertEqual(smoke.owned_runs([unrelated,owned],'gate-good'),[owned])
