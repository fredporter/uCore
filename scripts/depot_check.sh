#!/usr/bin/env bash
# Verify the Depot and leave a receipt. Owner: uCore Engineering.
#
# Three questions, answered together: is every artifact intact, does every artifact
# have provenance, and would an offline rebuild actually work. `sonic depot verify`
# alone answers the first and records nothing, so this writes a receipt with the
# manifest digest, per-artifact results and the coverage verdict.
#
#   scripts/depot_check.sh            # check, write a receipt
#   scripts/depot_check.sh --no-drill # skip the (slow) full restore
#
# Exits non-zero if any artifact is missing, corrupt, uncatalogued or fails to restore.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
DEPOT="${SONIC_DEPOT_ROOT:-$HOME/Code/Depot}"
RECEIPTS="$DEPOT/receipts"
SONIC_DIR="$HOME/Code/SonicScrewdriver/cli"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$RECEIPTS/depot-check-$STAMP.json"
DRILL=1
[ "${1:-}" = "--no-drill" ] && DRILL=0

# The Sonic CLI needs its own interpreter: click and its other dependencies live
# in SonicScrewdriver's virtual environment, and a bare `python3` on this host does
# not have them. Without this the verify pass failed for every artifact with an
# import traceback, and the receipt read like 25 corrupt files. Override with
# SONIC_PYTHON when the environment lives somewhere else.
PY="${SONIC_PYTHON:-$HOME/Code/SonicScrewdriver/.venv/bin/python}"
[ -x "$PY" ] || PY="python3"

status=0
mkdir -p "$RECEIPTS"

verify_json="[]"
while IFS= read -r id; do
  out="$(cd "$SONIC_DIR" && "$PY" -m sonic.cli depot verify "$id" --depot "$DEPOT" 2>&1)"
  if printf '%s' "$out" | grep -q 'integrity OK'; then
    entry="{\"id\": \"$id\", \"status\": \"ok\"}"
  else
    entry="{\"id\": \"$id\", \"status\": \"failed\", \"detail\": \"$(printf '%s' "$out" | head -1 | tr '"' "'")\"}"
    status=1
  fi
  verify_json="$(printf '%s' "$verify_json" | python3 -c "import json,sys;d=json.load(sys.stdin);d.append(json.loads(sys.argv[1]));print(json.dumps(d))" "$entry")"
done < <(python3 -c "import json,pathlib,sys;m=json.loads((pathlib.Path('$DEPOT')/'depot_manifest.json').read_text());print('\n'.join(sorted(m)))")

coverage_out="$(python3 scripts/depot_coverage.py --json 2>&1)" || status=1
coverage_ok="$(printf '%s' "$coverage_out" | python3 -c "import json,sys;d=json.load(sys.stdin);print(str(d['ok']).lower())" 2>/dev/null || echo false)"

drill_ok="skipped"
if [ "$DRILL" -eq 1 ]; then
  if python3 scripts/depot_drill.py >/tmp/depot-drill.out 2>&1; then drill_ok="true"; else drill_ok="false"; status=1; fi
  drill_line="$(tail -1 /tmp/depot-drill.out)"
fi

manifest_sha="$(shasum -a 256 "$DEPOT/depot_manifest.json" | awk '{print $1}')"
python3 - "$OUT" "$STAMP" "$manifest_sha" "$verify_json" "$coverage_ok" "$drill_ok" "$status" <<'PY'
import json, pathlib, sys
out, stamp, manifest_sha, verify_json, coverage_ok, drill_ok, status = sys.argv[1:8]
receipt = {
    "schema": "ucore.depot.check/1",
    "at": stamp,
    "manifest_sha256": manifest_sha,
    "artifacts": json.loads(verify_json),
    "coverage_ok": coverage_ok == "true",
    "drill_ok": drill_ok if drill_ok == "skipped" else drill_ok == "true",
    "ok": int(status) == 0,
}
pathlib.Path(out).write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(f"receipt: {out}")
PY

printf 'artifacts: %s\ncoverage: %s\ndrill: %s\n' "$(printf '%s' "$verify_json" | python3 -c 'import json,sys;print(len(json.load(sys.stdin)))')" "$coverage_ok" "$drill_ok"
[ -n "${drill_line:-}" ] && printf '%s\n' "$drill_line"
if [ "$status" -eq 0 ]; then echo "depot check passed"; else echo "depot check FAILED"; fi
exit "$status"
