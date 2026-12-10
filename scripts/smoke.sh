#!/usr/bin/env bash
# End-to-end CLI smoke: gallery spec -> generate -> check -> BOM fit -> gate ->
# validate the exact JLC upload files. Requires kicad-cli and a configured
# labelled fixture or snapshot parts provider.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${1:-$(mktemp -d /tmp/pcbai-smoke.XXXXXX)}"
SPEC="${PCBAI_SMOKE_SPEC:-$ROOT/examples/fast-test/spec.yaml}"
PROJECT="$WORK/project"

for tool in pcbai kicad-cli node python3; do
  command -v "$tool" >/dev/null || { echo "smoke requires $tool on PATH" >&2; exit 2; }
done

mkdir -p "$WORK"
echo "smoke workspace: $WORK"

pcbai generate "$SPEC" --out "$PROJECT" --overwrite --json >"$WORK/generate.json"
python3 - "$WORK/generate.json" <<'PY'
import json, sys
body = json.load(open(sys.argv[1]))
assert body["ok"] is True, body
print("generate: ok")
PY

pcbai check "$PROJECT" --validators parity,review,dfm,erc,drc,local --json >"$WORK/check.json"
python3 - "$WORK/check.json" <<'PY'
import json, sys
body = json.load(open(sys.argv[1]))
assert body["ok"] is True, body
errors = body["data"]["summary"]["errors"]
assert errors == 0, body["data"]["summary"]
print("check: 0 errors")
PY

pcbai bom fit "$PROJECT" --boards 5 --json >"$WORK/bom-fit.json"
python3 - "$WORK/bom-fit.json" <<'PY'
import json, sys
body = json.load(open(sys.argv[1]))
assert body["ok"] is True, body
unfitted = [line for line in body["data"]["lines"] if line["fit"]["status"] != "fitted"]
assert not unfitted, unfitted
print(f"bom fit: {len(body['data']['lines'])} fitted lines")
PY

pcbai gate run "$PROJECT" --boards 5 --json >"$WORK/gate.json"
python3 - "$WORK/gate.json" <<'PY'
import json, sys
body = json.load(open(sys.argv[1]))
assert body["ok"] is True, body
assert body["data"]["status"] == "ready_for_signoff", body["data"]["status"]
assert not body["data"]["blocking"], body["data"]["blocking"]
assert not body["data"]["unfitted"], body["data"]["unfitted"]
print("gate: ready_for_signoff")
PY

RELEASE_DIR="$(find "$PROJECT/order" -mindepth 1 -maxdepth 1 -type d -name 'v*' | sort | tail -1)"
test -n "$RELEASE_DIR"
pcbai release "$RELEASE_DIR" --check --json >"$WORK/release-check.json"
python3 - "$WORK/release-check.json" <<'PY'
import json, sys
body = json.load(open(sys.argv[1]))
assert body["ok"] is True, body
assert body["data"]["ok"] is True, body["data"]
print("release check: ok")
PY

echo "smoke: ok"
