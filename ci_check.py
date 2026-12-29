"""CI entrypoint: verify all local reports and labeled scenario assertions.

No credentials, external calls or deployment actions. Report changes require an
explicit review of fixture labels and committed expected reports.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
REPORTS=(
 ('gatelab.py','examples/suite.json','examples/report.json'),
 ('gatelab.py','examples/multi-metric-suite.json','examples/multi-metric-report.json'),
 ('telemetry_replay.py','examples/telemetry-suite.json','examples/telemetry-report.json'),
 ('regression_replay.py','examples/regression-suite.json','examples/regression-report.json'),
 ('recovery_replay.py','examples/recovery-suite.json','examples/recovery-report.json'),
 ('argo_reference.py','examples/argo-reference-suite.json','examples/argo-reference-report.json'),
 ('compare_lifecycle.py',None,'examples/argo-lifecycle-report.json'),
 ('policy_diff.py',None,'examples/policy-diff-report.json'),
)
def verify_report(actual,expected):
    try: return json.loads(actual)==json.loads(expected)
    except (ValueError,TypeError): return False

def run(root=ROOT):
    result=[]
    for script,fixture,report in REPORTS:
        cmd=[sys.executable,script]+([fixture] if fixture is not None else [])
        p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=90)
        expected=(root/report).read_bytes()
        match=p.returncode==0 and verify_report(p.stdout,expected)
        result.append(dict(report=report,returncode=p.returncode,match=match,
                           observed_sha256=hashlib.sha256(p.stdout).hexdigest(),
                           expected_sha256=hashlib.sha256(expected).hexdigest()))
        if not match and p.stderr: print(p.stderr.decode(errors='replace')[:2000],file=sys.stderr)
    return {'reports':result,'summary':{'reports_checked':len(result),'report_mismatches':sum(not x['match'] for x in result)}}
if __name__=='__main__':
    try:
        r=run(); print(json.dumps(r,indent=2));sys.exit(int(r['summary']['report_mismatches']>0))
    except (OSError,subprocess.TimeoutExpired) as e:
        print(f'CI error: {e}',file=sys.stderr);sys.exit(2)
