# Validation and benchmark

## Reproducibility checkpoint — December 29, 2026

The initial hosted workflow executed commit [d29eccbb](https://github.com/suranaveen-1984/gatecontract-replay/commit/d29eccbb9d8aabb26f02897a81f2931520892dd1), [run #2](https://github.com/suranaveen-1984/gatecontract-replay/actions/runs/52614018298). All three jobs completed successfully. The run used Python 3.12.16, Go 1.23.4, an isolated Kubernetes API server and etcd, and kind v0.23.0 with Kubernetes v1.29.4. The node-based case uses the pinned Argo Rollouts v1.8.3 release manifest. These are fixed comparison versions, not current-version recommendations.

| Check | Observed result |
|---|---|
| Python unit tests | 63 passed |
| Deterministic report check | 8 matched; 0 mismatches |
| Isolated API/controller integration | 6 case subtests passed; 12 synthetic HTTP requests |
| Full kind rollout smoke | 3 cases passed |
| Hosted synthetic benchmark | Completed; artifact downloaded and verified |

Earlier native source-package checkpoint: 66 original upstream analysis-package tests, 20 reference characterization cases and 72 phase-slot matches against actual v1.8.3 metric-status code. See [native manifest](validation/native-test-manifest-2026-12-29.json). This is not the entire upstream suite or an arbitrary version compatibility test. The underlying local raw native receipts are retained separately.

## Kubernetes API cases

The native analysis controller wrote status to a disposable real API server, with an isolated local HTTP provider. The test checks the persisted terminal phase and measurement history.

| Case | Native phase | Measurement sequence | HTTP calls |
|---|---|---|---:|
| Healthy | Successful | Successful, Successful | 2 |
| Confirmed failure | Failed | Failed | 1 |
| Unknown evidence | Inconclusive | Inconclusive | 1 |
| Transient provider error | Successful | Error, Successful, Successful | 3 |
| Persistent provider error | Error | Error, Error | 2 |
| Flapping cumulative budget | Failed | Failed, Successful, Failed | 3 |

## Disposable cluster cases

| Synthetic HTTP response | Native AnalysisRun phase | Native Rollout phase |
|---|---|---|
| Good | Successful | Healthy |
| Bad | Failed | Degraded (abort=true) |
| Unknown | Inconclusive | Paused |

The successful rollout reached two ready and two updated replicas, with stable and current replica hashes equal. The other outcomes were asserted by the smoke harness. This is native replica-based canary behavior against a synthetic HTTP service, not a claim about Istio traffic weighting, real Datadog queries or production rollout impact.

## Behavioral comparison

The synthetic corpus consists of 24 scenarios and eight alternative policies, each evaluated against the same reference policy and same observation sequence.

| Metric | Count |
|---|---:|
| Pairwise comparisons | 192 |
| Changed final aggregate outcome | 10 |
| Changed final lifecycle state | 24 |
| Same aggregate, changed lifecycle state | 14 |
| Same lifecycle state, changed decision trajectory | 11 |
| State or trajectory changes | 35 |
| Additional differences hidden by aggregate-only comparison | 25 |
| Explicitly labeled pairs | 21 |
| Expected assertions | 70 |
| Assertion mismatches | 0 |

The counts come from [policy-diff-report.json](../examples/policy-diff-report.json) and the hosted benchmark. The uncovered differences are not necessarily regressions; remaining unlabeled pairs are exploratory. This compares two reporting techniques on one constructed corpus, not GateContract Replay versus another tool's performance.

## Hosted performance

Three successive timed repetitions per scale on the hosted runner; fixed synthetic inputs, in-memory comparisons only. Network, report serialization and disk I/O are excluded.

| Comparisons per trial | Median time (s) | Median comparisons/sec |
|---|---:|---:|
| 192 | 0.115935 | 1,656.10 |
| 1,920 | 0.698776 | 2,747.66 |

[Original benchmark JSON](validation/benchmark-hosted-2026-12-29.json) includes environment and fixture fingerprints, all trial times, and counts. Repeated inputs are not distinct workloads. No production performance guarantee or independent benchmark.

## Artifact receipts

The original ZIP bytes were downloaded and each SHA-256 matched its GitHub artifact digest. GitHub lists expiration as March 29, 2027; raw ZIPs are retained separately for auditability.

| Artifact | ID | SHA-256 |
|---|---:|---|
| Benchmark | [18182718994](https://github.com/suranaveen-1984/gatecontract-replay/actions/runs/52614018298/artifacts/18182718994) | `99328a98211dde1b22291e4dd16d6ee293da1e237cd14bcf2616019c4cf2b383` |
| API integration | [18182234642](https://github.com/suranaveen-1984/gatecontract-replay/actions/runs/52614018298/artifacts/18182234642) | `fcdf56cab30979d687a4f4d97381e7351e93694f18b84de54befe47519e775c1` |
| kind smoke | [18184377395](https://github.com/suranaveen-1984/gatecontract-replay/actions/runs/52614018298/artifacts/18184377395) | `9565512b4048de8b8a40e9409bec8358e260a7e71bca4bfe7abb84f06ee0b7d1` |

## Re-run

```sh
python -m unittest discover -s tests -v
python ci_check.py
python benchmark.py --repeats 3 --scales 1 10
```

The workflow manual dispatch has separate `run_api` and `run_kind` toggles. Use both on an isolated GitHub-hosted runner to repeat the full integration checks. For local isolated API testing use Go 1.23.4 and `bash ci/run_api_integration.sh api-evidence`. The kind harness requires Docker, kind v0.23.0 and kubectl v1.29.4; run only on a disposable host using `python conformance/kubernetes/kind_smoke.py --run-disposable-cluster --output kind-evidence`.

For native metric characterization, extract the v1.8.3 upstream archive in scratch, verify the hashes in the native manifest, copy `conformance/argo_native_test.go.txt` as `analysis/gatecontract_reference_test.go`, and set `GATECONTRACT_REFERENCE_SUITE` and `GATECONTRACT_REFERENCE_REPORT` to absolute paths of the corresponding JSON examples. Execute the commands in the native manifest using Go 1.23.4.

## Limitations and future validation

- Only selected native behavior and fixed upstream versions are tested. Argo dry-run, arbitrary provider expressions and live telemetry adapters are not supported by the reference.
- The initial run used older action versions that emitted Node.js 20 deprecation warnings. The release candidate below changes those pinned versions and replaces mutable workload image tags.
- The Prometheus fixture is prepared but not executed. Adjacent-tool comparisons are documentation-based; no executed comparative validation or exclusive novelty claim.
- No independent evaluation, production reliability improvement, or adoption has been established. Treat this as a reproducible development checkpoint.

## Release-candidate dependency hardening

The new CI action commits were resolved from their official release tags and their exact action descriptors verified to use Node.js 24. Checkout retains credential persistence disabled and the workflow retains read-only repository permissions. The kind and kubectl binary checks use fixed versioned checksums.

The synthetic Python workload and the Argo controller use immutable multi-platform manifest digests; the original upstream Argo manifest is checked byte-for-byte before replacing precisely one controller image field. The original and patched manifest hashes and verified registry sources are recorded in [dependency pins](validation/dependency-pins-2026-12-29.json). Raw registry manifest bytes were hashed and matched published digests, including the Linux/amd64 child manifests. kind's node image was already digest-pinned.

The smoke suite records the requested digest references and actual ready container image IDs for the controller, synthetic provider and three workload rollouts. The runtime image ID may identify a platform-specific image or config rather than the multi-platform index. This is a reproducibility measure, not a vulnerability assessment or proof that these historical versions are suitable for production. Final hosted validation of the hardened source commit completed successfully; see the following checkpoint.

## Final hardened source validation — December 29, 2026

[Run #6](https://github.com/suranaveen-1984/gatecontract-replay/actions/runs/52618182807) executed code commit [61ddaf8](https://github.com/suranaveen-1984/gatecontract-replay/commit/61ddaf8ed718a4c21d7c4045b3f2272b671be0d2). All three jobs passed. No workflow warning or Node.js deprecation-warning lines were observed in the three fetched job logs. The release documentation was updated after this code checkpoint; the executable sources, fixtures and workflow were not changed.

- 67 regression tests and 8 deterministic reports passed in hosted CI (zero mismatches).
- All six real API/controller integration cases passed.
- All three disposable kind scenarios passed: Successful/Healthy, Failed/Degraded with abort, and Inconclusive/Paused.
- The downloaded image receipt shows the requested immutable references and observed runtime image IDs for the controller, synthetic provider and each rollout. All twelve reported ready-container receipts matched their expected index digest. This does not attest to vulnerability status.
- All three downloaded artifact ZIP digests matched the GitHub artifact metadata. [Final receipt summary](validation/final-validation-2026-12-29.json) and [final hosted benchmark](validation/benchmark-final-2026-12-29.json) provide durable reproducible records. ZIP artifacts expire according to GitHub retention; raw receipts are archived separately.

The final run measured the same 192 synthetic comparisons and observed 35 lifecycle/trajectory differences versus 10 aggregate-only differences, with zero labeled assertion mismatches. The median durations for 192 and 1,920 repeated comparisons were 0.221038 s and 1.126365 s, respectively. These figures are specific to that runner and fixed corpus; they are not independent production performance results.
