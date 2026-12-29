# Roadmap and evaluation

## v0.1.0 candidate

Goal: give platform engineers a reproducible way to evaluate a change to release decision rules on identical observations, including changed decisions that equal aggregate verdicts hide.

- Obtain candid independent feedback on the problem and usefulness of the report.
- Verify that the walkthrough works in an independent environment. Record actual versions, expected and observed results, and any reproducible problems.
- Compare the workflow with native Argo analysis, Flagger, Kayenta, Prometheus rule tests and OPA policy tests; avoid implying these tools cannot deliver equivalent behavior when configured or extended.
- Evaluate whether an explicit expected-change allowlist, schema versioning, and a limited adapter for native analysis policies would reduce implementation friction.
- Prioritize feedback-backed improvements and regression cases, rather than optimizing for GitHub metrics.

## Evidence of utility

Record only real feedback, issue reports, external contributions, documented integrations and voluntarily shared outcomes. Use a small reproducible baseline; distinguish synthetic benchmark differences from real avoided errors. Obtain permission before naming users or disclosing results. No independent adoption, production impact, or unique-invention claim has been established.
