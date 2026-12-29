import copy
import hashlib
import importlib.util
from pathlib import Path
import unittest
import re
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

    def test_all_fixture_images_are_digest_pinned(self):
        for item in smoke.fixtures()['items']:
            if item['kind'] in ('Rollout','Deployment'):
                for c in item['spec']['template']['spec']['containers']:
                    self.assertEqual(c['image'],smoke.IMAGE)
                    self.assertRegex(c['image'],r'@sha256:[0-9a-f]{64}$')
        self.assertRegex(smoke.NODE,r'@sha256:[0-9a-f]{64}$')
        self.assertRegex(smoke.ARGO_IMAGE,r'@sha256:[0-9a-f]{64}$')

    def test_pin_manifest_validates_bytes_and_exactly_one_image(self):
        raw=b'containers:\n  - image: '+smoke.ARGO_TAG.encode()+b'\n'
        digest=hashlib.sha256(raw).hexdigest()
        self.assertIn(smoke.ARGO_IMAGE.encode(),smoke.pin_controller_manifest(raw,digest))
        with self.assertRaisesRegex(RuntimeError,'hash mismatch'):
            smoke.pin_controller_manifest(raw,b'wrong')
        for bad in (b'other: value\n',raw+raw):
            with self.assertRaisesRegex(RuntimeError,'exactly one'):
                smoke.pin_controller_manifest(bad,hashlib.sha256(bad).hexdigest())

    def test_runtime_receipt_requires_pinned_spec_and_ready_image_id(self):
        pod={'metadata':{'name':'synthetic-pod'},'spec':{'containers':[{'name':'web','image':smoke.IMAGE}]},
             'status':{'containerStatuses':[{'name':'web','ready':True,'imageID':'sha256:synthetic'}]}}
        self.assertEqual(smoke.ready_image_receipts([pod],'web',smoke.IMAGE)[0]['image_id'],'sha256:synthetic')
        bad=copy.deepcopy(pod);bad['spec']['containers'][0]['image']='python:latest'
        with self.assertRaisesRegex(RuntimeError,'unexpected image'):
            smoke.ready_image_receipts([bad],'web',smoke.IMAGE)
        bad=copy.deepcopy(pod);bad['status']['containerStatuses'][0]['ready']=False
        with self.assertRaisesRegex(RuntimeError,'no ready image'):
            smoke.ready_image_receipts([bad],'web',smoke.IMAGE)

    def test_workflow_uses_full_action_shas_and_fixed_binary_checksum(self):
        workflow=(ROOT/'.github/workflows/replay-ci.yml').read_text()
        refs=re.findall(r'^[ \t]*- uses: (\S+)',workflow,re.MULTILINE)
        self.assertEqual(len(refs),9)
        for ref in refs:
            self.assertRegex(ref,r'@([0-9a-f]{40})$')
        self.assertIn('10e343861c3cb0010161e703307ba907add2aeeeaffc6444779ad915f9889c88',workflow)
        self.assertNotIn('kubectl.sha256 -o',workflow)
