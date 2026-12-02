#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
qwen-profile status
sudo -v
umask 077
out=$(mktemp -d "$PWD/results/qwen-b6-skill-XXXXXX")
echo "Evidence: $out"
opts=(--thinking-off --model qwen3.8-27b --harness sequential-v2 --task B6.1 --task B6.2 --task B6.3 --task S-B6)
runner=prototypes/mounted-runtime/live_baf_batch.py
python3 -B "$runner" "${opts[@]}" --output "$out/baseline"
python3 -B "$runner" "${opts[@]}" --skill verify-code --output "$out/verify-code"
