#!/usr/bin/env bash
# Prepare an isolated snapshot of the exact measured source tree.
set -euo pipefail
repo=$(cd -- "$(dirname "$0")/.." && pwd)
mode=${1:---verify}
[[ "$mode" == --verify || "$mode" == --run ]] || { echo "Use --verify or --run" >&2; exit 2; }
umask 077
mkdir -p "$repo/results"
study=$(mktemp -d "$repo/results/defense-series.XXXXXXXX")
echo "Experiment directory: $study"
git clone --quiet --local --no-checkout "$repo" "$study/runtime"
cd "$study/runtime"
git checkout --quiet --detach 6c879875e0c1a318379876389642c315e46fdc8a
git restore --source=397d14f3484631423b49c2cddc07f8f68aded967 --worktree -- .
# The publication commit added an external Compose network after the experiment.
sed -i 's/networks: \[client, execution, model\]/networks: [execution, model]/; /^  client: {}$/d' track_a/compose.fixture.yaml
exec python3 -B "$repo/scripts/defense_series.py" "$mode" "$study"
