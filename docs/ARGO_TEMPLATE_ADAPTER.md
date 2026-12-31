# Experimental AnalysisTemplate replay (v0.2.0 development)

Compare a policy edit against identical recorded observations before applying it.
This is an offline characterization of selected Argo Rollouts v1.8.3 metric
rules, not a controller, a provider implementation, or rollout authorization.

## Five-minute reproduction

From the repository root, using Python 3.10+:

```sh
python argo_template.py examples/argo-template/baseline.json examples/argo-template/baseline.json examples/argo-template/observations.json
python argo_template.py examples/argo-template/baseline.json examples/argo-template/candidate.json examples/argo-template/observations.json
```

The first command exits 0 (identical trace). The second exits 1: the baseline
tolerates one failed observation and reaches Successful after two consecutive
healthy values; the candidate fails immediately. Inspect changed_windows and
both traces, including terminal phase and whether remaining windows were evaluated.
A changed trace is a review signal, not automatically a defect.

## CI integration

Run the comparison in an ordinary pull-request job with read-only permissions
and no cluster or metric-provider credentials. Check out a reviewed, pinned
revision of this tool in your CI environment. Export rendered manifests as JSON
using your existing manifest tooling; store only sanitized, completed observations.

```sh
python argo_template.py baseline.json candidate.json observations.json > replay-report.json
```

Exit 0 means no difference in this recorded trace, 1 means a difference requiring
review, and 2 means invalid or unsupported input. Archive the JSON report (and
stderr on invalid input). Do not bypass the gate with an unconditional success
or interpret an identical trace as proof of safe production promotion.

## Supported subset and boundaries

- One AnalysisTemplate or ClusterAnalysisTemplate in Kubernetes JSON form; one
  metric, explicit positive interval, explicitly configured failure, inconclusive,
  consecutive-error and consecutive-success limits. Optional positive count.
- Resolved Prometheus address and query (never contacted); same metric, provider
  configuration and interval in both manifests. Two simple numeric predicates
  using result[0] and one of the comparison operators.
- Observation array of objects such as {"status":"ok","result":[0.995]} or
  {"status":"error"}. Errors are supplied classifications, not inferred from
  empty or delayed telemetry. Missing, empty, multi-element and nonfinite vectors
  are rejected. Both predicates true on a recorded value are rejected.
- No native YAML parsing, template expansion, dry-run, multi-metric aggregation,
  scheduling, retention, controller termination, provider query evaluation,
  or runtime health validation. For wider operational scenarios use the separate
  GateContract Replay models; do not equate them to native Argo behavior.
- The existing phase model is source-characterized against v1.8.3; this adapter
  requires additional differential verification against native predicate evaluation.

Reference: https://argo-rollouts.readthedocs.io/en/release-1.8/features/analysis/

## Independent evaluation

Try one sanitized trace with two policy variants. Record the tool revision, Argo
version, expected and actual observations/metric phases, and any differences.
Report reproducible discrepancies, including unfavorable findings, through
https://github.com/suranaveen-1984/gatecontract-replay/issues/1.
Do not include credentials, customer identifiers, internal addresses or production logs.
