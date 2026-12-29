# Quick start and review workflow

Run from the repository root. Python 3.10 or later is required.

## 1. Compare threshold policies

```sh
python gatelab.py examples/suite.json
```

The example compares baseline p95-like numeric threshold 200 (one allowed failure) with candidate 180 (zero allowed failures); these are invented numbers, not a recommended production configuration. The `regression` fixture [100, 185, 120] moves from pass to fail, because 185 exceeds the candidate threshold. Missing or insufficient samples can be inconclusive, but a confirmed excess failure count has precedence.

Expected result: six scenarios, two changed outcomes, no label mismatches. Exit codes: 0 = labels matched; 1 = expected result mismatch; 2 = invalid input.

## 2. Examine a masked lifecycle change

```sh
python policy_diff.py > policy-diff-output.json
python - <<'PY'
import json
with open('policy-diff-output.json') as f:
    report = json.load(f)
case = next(c for c in report['comparisons']
            if c['scenario'] == 'hold expires before late healthy data'
            and c['variant'] == 'shorter_hold')
print('baseline:', case['baseline']['outcome'], case['baseline']['first_escalation_slot'])
print('candidate:', case['candidate']['outcome'], case['candidate']['first_escalation_slot'])
print('masked decision change:', case['masked_decision_change'])
PY
```

Expected:

```text
baseline: inconclusive 7
candidate: inconclusive 5
masked decision change: True
```

A reviewer can inspect the changed window, reason and action result rather than treating the equal aggregate outcomes as equivalent. Slot numbers are synthetic, not production timestamps.

## 3. Change a contract deliberately

Copy an existing fixture into a working directory; keep the original committed fixture. Modify a baseline or candidate policy field (for example, threshold or failure budget), and explicitly label the expected results. Run the appropriate replay CLI. For the full matrix, read `examples/policy-diff-suite.json` and `examples/recovery-suite.json`; edit one variant in a branch, review the changed decisions and labels, then intentionally update the expected checked-in report if warranted. Do not blindly overwrite an unexpected report.

Additional commands:

```sh
python gatelab.py examples/multi-metric-suite.json
python telemetry_replay.py examples/telemetry-suite.json
python regression_replay.py examples/regression-suite.json
python recovery_replay.py examples/recovery-suite.json
python argo_reference.py examples/argo-reference-suite.json
python compare_lifecycle.py
python -m unittest discover -s tests -v
python ci_check.py
python benchmark.py --repeats 3 --scales 1 10
```

Only the explicitly opted-in integration jobs in GitHub Actions start an isolated Kubernetes test environment. Ordinary replay commands do not require network access or a cluster. See [validation instructions](VALIDATION.md).
