# Third-party references

GateContract Replay's Python engine uses the Python standard library. Its optional validation harnesses download or run separately distributed third-party software; they do not bundle those upstream distributions.

- [Argo Rollouts v1.8.3](https://github.com/argoproj/argo-rollouts/tree/v1.8.3), [upstream license](https://github.com/argoproj/argo-rollouts/blob/v1.8.3/LICENSE). The limited reference model is an independent characterization of selected metric-status rules. The native Go harnesses run against an extracted upstream checkout in scratch.
- [Kubernetes](https://github.com/kubernetes/kubernetes), [kind](https://github.com/kubernetes-sigs/kind) and [controller-tools envtest](https://github.com/kubernetes-sigs/controller-tools) are used in optional isolated integration testing.
- [Go](https://go.dev/), [Python](https://www.python.org/) and synthetic Python workload image dependencies retain their upstream terms.
- CI uses separately distributed GitHub Actions, identified by immutable commit IDs in the workflow.

Upstream names identify the tools tested or referenced; no affiliation, endorsement or certification is claimed. The project's license does not replace third-party licenses. If packaging any third-party component in a future distribution, review its exact version, license and notices at that time.
