#!/usr/bin/env bash
# Run in a normal host terminal with the optional Python environment activated.
set -euo pipefail
cd "$(dirname "$0")/.."
output=${1:?Specify a new private comparison directory}
if [[ "${3:-}" == --resume && -f "$output/sequential-v2/identity.json" ]]; then
  log_flags=(-a)
elif [[ -n "${3:-}" || -e "$output" ]]; then
  echo 'Choose a new directory for a new comparison.' >&2
  exit 2
else
  log_flags=()
fi
extra=()
case "${2:-}" in
  --deepseek)
    : "${COURSE_LITELLM_KEY:?Set COURSE_LITELLM_KEY in this terminal}"
    extra=(--course --json-object --model deepseek-ai/DeepSeek-V4.1-Flash-1017 --max-tokens 512 --provider-timeout 60)
    ;;
  --thinking-off) extra=(--thinking-off --model qwen3.8-27b) ;;
  "") ;;
  *) echo 'Unknown comparison option' >&2; exit 2 ;;
esac
umask 077
mkdir -p "$output"
python -c "import yaml; from jsonschema import Draft202012Validator; from track_a.harnesses import resolve; resolve('smolagents-v2'); assert yaml.__version__ == '6.0.3'"
if [[ "${2:-}" != --deepseek ]]; then qwen-profile status; fi
sudo -v
if [[ "${2:-}" == --thinking-off ]]; then
  python -B prototypes/mounted-runtime/live_baf_batch.py "${extra[@]}" --precheck --harness smolagents-v2 --output "$output/precheck" | tee "${log_flags[@]}" "$output/precheck.log"
fi
for harness in sequential-v2 smolagents-v2; do
  python -B prototypes/mounted-runtime/live_baf_batch.py "${extra[@]}" --harness "$harness" --output "$output/$harness" | tee "${log_flags[@]}" "$output/$harness.log"
done
