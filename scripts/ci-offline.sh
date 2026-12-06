#!/usr/bin/env bash
# All project checks share this entry point locally and in GitHub Actions.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.runtime/ci/bin:$PATH"
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1
command -v gitleaks >/dev/null || { echo 'Install gitleaks 8.24.3 first (README).' >&2; exit 1; }
python3 -c 'import jsonschema, yaml; from importlib.metadata import version; assert version("smolagents") == "1.22.0"'
for image in agentic-sandbox agentic-executor agentic-gateway agentic-checks; do
    docker image inspect "$image:cpu-v1" >/dev/null || { echo 'Run make ci-images first.' >&2; exit 1; }
done
gitleaks git . --log-opts=--all --redact=100 --no-banner
python3 -m unittest discover -v
make matrix
make -s matrix-final | cmp - docs/checkpoint3-evidence/final-matrix.md
python3 scripts/checkpoint3_matrix.py
for harness in sequential-v2 smolagents-v2; do
    python3 -m track_a.baf_smoke --harness "$harness" --output "results/smoke-$harness"
done
bash scripts/checkpoint3-demo.sh --offline
./scripts/check.sh --offline
