# Architecture

## Offline decision comparison

```mermaid
flowchart LR
    O["Ordered observations (JSON)"] --> V["Validate input and label expectations"]
    B["Baseline contract"] --> A["Baseline replay"]
    C["Candidate contract"] --> D["Candidate replay"]
    V --> A
    V --> D
    A --> F["Compare outcome, lifecycle and slots"]
    D --> F
    E["Explicit expectations"] --> F
    F --> R["Deterministic JSON report"]
    R --> CI["CI report check"]
    R --> H["Human policy review"]
```

The same immutable observation sequence is passed to each policy. The recovery module evaluates a composed, experimental contract, not the native Argo state machine. No path from this diagram connects to a live rollout or executes a promotion or rollback.

## Evidence and lifecycle

- Completed windows and sufficient per-route request counts are required before evaluating ratios and percentiles. Missing, delayed, and insufficient observations are represented separately from confirmed bad measurements.
- Post-warm-up cumulative per-route failure counts and consecutive failures are independent; one healthy slot does not wipe the cumulative count. Runtime health is a separate supplied signal, not automatically inferred from HTTP success.
- A bounded hold can escalate; an expired hold does not unlock just because a late green observation appears. Fresh evaluation and recorded owner confirmation are explicit inputs. Recorded overrides never bypass the replay's gate.
- The comparison checks state, reason, action result, and whether the window was used for metric decisions. It also retains diagnostic context (e.g. failure counts and streaks).
- Canonical JSON SHA-256 digests identify the input and policies; they are not signatures or evidence of authorship.

## Separate validation track

```mermaid
flowchart TD
    F["Synthetic fixtures"] --> U["Python tests and deterministic reports"]
    F --> N["Pinned Argo metric characterization"]
    N --> A["Argo analysis controller + isolated API and etcd"]
    A --> K["Disposable kind cluster: native rollout smoke"]
    U --> E["Validation receipts"]
    K --> E
```

The arrows indicate increasing test scope, not an algorithmic dependency. The Argo reference uses already classified single-metric phases. Native tests validate the pinned upstream behavior, not equivalence of the custom recovery policy. The kind suite uses a synthetic HTTP service, not Datadog or Istio.

The project is a source-based command-line prototype. Schema stability, arbitrary AnalysisTemplate translation, production telemetry connectors, statistical inference, and general controller compatibility are outside v0.1.0.
