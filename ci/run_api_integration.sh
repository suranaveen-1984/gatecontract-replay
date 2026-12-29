#!/usr/bin/env bash
# Explicit disposable control-plane integration. No ambient kubeconfig/cluster.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
output="${1:-$root/api-evidence}"
mkdir -p "$output"; output="$(cd -- "$output" && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf -- "$tmp"' EXIT
fetch() {
  local optional="$1" url="$2" dst="$3"
  if [[ -n "$optional" ]]; then cp -- "$optional" "$dst"; else curl -fsSL --max-time 120 "$url" -o "$dst"; fi
}
fetch "${GCR_ARGO_ARCHIVE:-}" https://github.com/argoproj/argo-rollouts/archive/refs/tags/v1.8.3.tar.gz "$tmp/argo.tar.gz"
fetch "${GCR_ENVTEST_ARCHIVE:-}" https://github.com/kubernetes-sigs/controller-tools/releases/download/envtest-v1.29.0/envtest-v1.29.0-linux-amd64.tar.gz "$tmp/envtest.tgz"
echo "ff8587c49c8bf02bc0c9454986ec8edb814d69c7aa67fce2b5ed47478395f0b2  $tmp/argo.tar.gz" | sha256sum -c -
echo "256020ab84ee6d8d55bd7a25f6abbfeefebade0d8d17cd7c3d1c3b08a9b4859454e97f4972dae8ba31388a4c70c5cc0828c4ff91308d76d65286a592586fbf96  $tmp/envtest.tgz" | sha512sum -c -
tar -xzf "$tmp/argo.tar.gz" -C "$tmp"
tar -xzf "$tmp/envtest.tgz" -C "$tmp"
cd "$tmp/argo-rollouts-1.8.3"
test "$(git hash-object analysis/analysis.go)" = 567998149c129c82b66163795735952bc8e087f4
test "$(git hash-object analysis/analysis_test.go)" = 07bacd5dd887c22c84be453d9316a8b1e8c9fde0
export GOTOOLCHAIN=local
go version | tee "$output/go-version.txt"
cp go.mod "$tmp/go.mod.original"
go get sigs.k8s.io/controller-runtime@v0.17.3 2>&1 | tee "$output/dependency-setup.log"
diff -u "$tmp/go.mod.original" go.mod > "$output/go.mod.diff" || true
cp "$root/conformance/kubernetes/api_controller_test.go.txt" analysis/gatecontract_api_test.go
export KUBEBUILDER_ASSETS="$tmp/controller-tools/envtest" KUBEBUILDER_ATTACH_CONTROL_PLANE_OUTPUT=true
go test ./analysis -run '^TestGateContractKubernetesAPI$' -v -count=1 -timeout 3m 2>&1 | tee "$output/api-controller.log"
