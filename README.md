# GateContract Replay

**v0.1.0 — Experimental open-source release**

GateContract Replay is an offline policy regression tool for progressive delivery. It compares two decision contracts on identical synthetic or explicitly recorded, nonconfidential observations. It reports when a policy edit changes an outcome, an endpoint-level decision, a hold or escalation, or the timing of a decision even when the final verdict is unchanged.

It does not query Datadog, connect to an existing cluster or authorize promotion or rollback. It is not an Argo Rollouts controller or a substitute for production validation.

## Quick start

Python 3.10+ (tested in CI on Python 3.12); no third-party Python packages or credentials.

```sh
git clone https://github.com/suranaveen-1984/gatecontract-replay.git
cd gatecontract-replay
python gatelab.py examples/suite.json
python policy_diff.py > policy-diff-output.json
python -m unittest discover -s tests -v
python ci_check.py
```

The first command that runs a replay returns six labeled scenarios: two changed final outcomes and zero mismatches. A deliberately failing candidate scenario is not a test failure if its expected label matches.

The full comparison runs 24 synthetic scenarios against eight alternative policies. It detects 35 changed lifecycle states or decision trajectories, compared with 10 changes visible in final aggregate verdicts alone. The 25 additional changes are not necessarily bugs or improvements. Of the 192 comparisons, 21 are explicitly labeled (70 assertions).

See the [walkthrough](docs/QUICKSTART.md) for an example in which both policies end inconclusive but escalate two slots apart.

## v0.2.0 development preview

[Experimental AnalysisTemplate adapter](docs/ARGO_TEMPLATE_ADAPTER.md): replay a supported single-metric manifest change against an identical recorded trace, with CI-oriented exit codes. This is a work in progress, not part of the v0.1.0 release.

## Architecture and scope

[Architecture and data flow](docs/ARCHITECTURE.md) · [Validation and benchmark](docs/VALIDATION.md) · [Roadmap](docs/ROADMAP.md)

| Component | Purpose |
|---|---|
| `gatelab.py` | Numeric contract comparison; single or multiple named metrics |
| `telemetry_replay.py` | Paired baseline/canary evidence, completed windows, traffic floors and runtime health |
| `regression_replay.py` | Baseline-relative regression decisions, cumulative budgets and failure streaks |
| `recovery_replay.py` | Bounded hold, retry cap, escalation, fresh evaluation and owner confirmation |
| `policy_diff.py` | Compare lifecycle states, decision trajectories and diagnostic context |
| `argo_reference.py` | Limited characterization of Argo Rollouts v1.8.3 single-metric behavior |
| `ci_check.py`, `benchmark.py` | Reproduce committed reports and measure synthetic comparison throughput |

## Validation status

The final hardened hosted validation passed 67 Python tests, eight deterministic reports, six isolated API/controller integration cases, and three actual disposable kind rollout cases. All three jobs passed and reported no Node.js deprecation warnings; the smoke run verified pinned image references. See [pinned evidence and scope](docs/VALIDATION.md). These are synthetic tests, not evidence of production reliability, real telemetry integration or independent adoption.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [third-party references](THIRD_PARTY_NOTICES.md). Fixtures must not contain proprietary data, identifiers, credentials or production logs. Reproducible technical feedback and contributions are welcome.

Licensed under [Apache License 2.0](LICENSE).
