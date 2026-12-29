# GateContract Replay

Private prototype for offline progressive-delivery decision-contract regression testing. Compare two policy versions against identical synthetic observations and detect changed per-metric outcomes, final verdicts and intermediate decision trajectories.

## Quick start

Python 3.10+; standard library only.

```sh
python gatelab.py examples/suite.json
python gatelab.py examples/multi-metric-suite.json
python telemetry_replay.py examples/telemetry-suite.json
python regression_replay.py examples/regression-suite.json
python recovery_replay.py examples/recovery-suite.json
python compare_lifecycle.py
python policy_diff.py
python -m unittest discover -s tests -v
python ci_check.py
python benchmark.py --repeats 3 --scales 1 10
```

The replay modules model missing telemetry, completed observation windows, per-route traffic floors, cumulative failure budgets, baseline-relative signals, bounded holds, recovery and independent health signals. They operate on supplied synthetic observations; they do not query telemetry or change deployments. The example reports are committed regression expectations. A passing test means expected outcomes matched, not that a release is safe.

## Integration checks

The native Argo Rollouts characterization and isolated Kubernetes API integration are pinned to Argo Rollouts v1.8.3. The optional kind smoke suite uses a disposable local cluster with synthetic workloads and checks native successful, failed and inconclusive analyses. GitHub Actions provides repeatable tests and artifacts; see the workflow for opt-in integration inputs.

This is not an Argo Rollouts controller, production release engine, or comprehensive compatibility assessment. Private development only; licensing and public release are not yet decided. No production metrics, employer data or production deployments are used.
