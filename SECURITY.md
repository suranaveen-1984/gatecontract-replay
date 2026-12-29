# Security

GateContract Replay is a development-stage offline tool. It is not suitable as an authoritative production release gate.

- Use synthetic or sanitized observations; never provide credentials, customer data, production logs or private URLs.
- The optional Kubernetes suite creates and removes a uniquely named kind cluster with an explicit kubeconfig and context. Run on a disposable machine or CI runner with the required container runtime. Never repurpose it against a production cluster.
- The API harness creates an isolated API and etcd control plane; it does not require an existing kubeconfig.
- Do not run unknown fixtures or unreviewed dependencies in a privileged environment.

For a potentially sensitive security report, contact the repository maintainer privately rather than opening a public issue; do not include secrets. Private vulnerability reporting is not yet verified as configured. Supported-version and response commitments will be decided before a stable release.
