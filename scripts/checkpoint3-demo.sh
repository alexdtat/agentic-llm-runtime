#!/usr/bin/env bash
# Run a disposable v2 fixture stack, then exercise the public client over HTTP.
set -euo pipefail
cd "$(dirname "$0")/.."
project="cp3-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
token() { python3 -c 'import secrets; print(secrets.token_hex(24))'; }
export PROBE_TOKEN="$(token)"
export V2_OWNER_TOKENS="{\"demo\":\"$PROBE_TOKEN\"}"
export V2_EXECUTOR_TOKEN="$(token)" V2_MODEL_TOKEN="$(token)" V2_PORT=0 RUNTIME_SKILLS=''
compose=(docker compose --project-name "$project" -f track_a/compose.fixture.yaml)
cleanup() { "${compose[@]}" down --volumes --rmi local; }
trap cleanup EXIT
"${compose[@]}" up --build --wait --wait-timeout 90 -d
address=$("${compose[@]}" port application 8080)
export RUNTIME_URL="http://$address"
export no_proxy=127.0.0.1,localhost NO_PROXY=127.0.0.1,localhost
echo "Application: $RUNTIME_URL"
cli() { python3 -m track_a.cli "$@"; }
sid=$(cli fixture-new)
echo "Сессия $sid"
rid=$(cli run "$sid" 'Запиши mock.txt и прочитай его обратно')
python3 - "$sid" "$rid" <<'PY'
import os
import sys
from track_a.client import Client

client = Client(os.environ['RUNTIME_URL'], os.environ['PROBE_TOKEN'])
sid, rid = sys.argv[1:]
run = client.wait_run(sid, rid)
if run['result']['status'] != 'completed' or run['cleanup_state'] != 'confirmed':
    raise SystemExit(f"Run failed: {run['result']}")
status, events = client.events(sid, 0)
if status != 200:
    raise SystemExit(f"Events HTTP {status}")
for event in events:
    if event['type'] == 'tool.started':
        print('Инструмент:', event['payload']['call']['tool'])
print('Ответ:', run['result']['answer'])
PY
cli run-collect "$sid" "$rid" | python3 -c '
import base64, json, sys
data = base64.b64decode(json.load(sys.stdin)["files"]["mock.txt"], validate=True)
if data != b"mock-ok\n":
    raise SystemExit("Unexpected content in mock.txt")
print("Содержимое mock.txt:", data.decode().rstrip())'
cli session-close "$sid"
