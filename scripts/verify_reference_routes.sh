#!/bin/bash
# AV-02 reference-route proof: real backend, disposable state, no frontend.
#
# Seeds a Binder, accepts and publishes an edition through the owning services,
# then starts the real uCore backend and exercises the read-only reference routes
# over HTTP. Nothing is written outside the temporary root and port 8485 is never
# used (that port belongs to the operator's frontend proof harness).
#
# Usage: scripts/verify_reference_routes.sh [port] [--serve]
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PORT=${1:-${AV02_PORT:-8486}}

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN > /dev/null 2>&1; then
  echo "Port $PORT is already in use; choose another port." >&2
  exit 2
fi

TMP=$(mktemp -d "${TMPDIR:-/tmp}/av02-proof.XXXXXX")
export UDOS_HOME="$TMP/udos"
export UDOS_VAULT_ROOT="$TMP/Vault"
export UDOS_SHARED_ROOT="$TMP/Shared"
export UDOS_PUBLIC_ROOT="$TMP/Public"
export UCORE_DATA_DIR="$TMP/data"
export UCORE_LOGS_DIR="$TMP/logs"
export UCORE_HOST=127.0.0.1
export PYTHONPATH="$ROOT/backend"
export PYTHONDONTWRITEBYTECODE=1
mkdir -p "$UDOS_HOME" "$UDOS_VAULT_ROOT" "$UDOS_SHARED_ROOT" "$UDOS_PUBLIC_ROOT" \
  "$UCORE_DATA_DIR" "$UCORE_LOGS_DIR"

PY="$ROOT/backend/.venv/bin/python"
echo "temp root: $TMP"

if [[ "${2:-}" == "--serve" ]]; then export AV02_DEMO=1; fi

# 1. Seed a Binder with two sources, accept an edition and publish it.
"$PY" - <<'PY'
import json
import os
from pathlib import Path

from app.flow import binder_engine
from app.services import intake_service

binder_engine.create_binder(
    binder_id="baby-shark",
    title="Baby Shark",
    outcome="Live proof of the reference catalogue",
)
bdir = binder_engine._existing_binder_dir("baby-shark")
for doc_id, name, payload in (
    ("src_tickets", "tickets.jsonl", b'{"ticket_id":"T-101","opened_on":"2026-11-02"}\n'),
    ("src_spend", "spend_windows.json", b'{"windows":[{"window_id":"W1","spend_cents":120000}]}\n'),
):
    meta = intake_service.intake_binder_source(
        binder_dir=bdir, file_name=name, content_bytes=payload, doc_id=doc_id
    )
    binder_engine.attach_source_to_binder(
        binder_id="baby-shark",
        doc_id=meta["doc_id"],
        file_name=meta["file_name"],
        source_sha256=meta["source_sha256"],
        markdown_path=meta["markdown_path"],
        original_path=meta["original_path"],
    )
data = binder_engine.get_binder("baby-shark")
binder_engine.update_draft("baby-shark", "# Baby Shark\n\nTickets: 1\n", data["draft_sha256"])
manifest = binder_engine.accept_edition("baby-shark")
receipt = binder_engine.publish_edition("baby-shark")
if os.environ.get("AV02_DEMO") == "1":
    binder_engine.create_binder(
        binder_id="tour-planning",
        title="Tour Planning",
        outcome="Synthetic tour schedule for the Library demo",
    )
    demo_binder = binder_engine._existing_binder_dir("tour-planning")
    tour = intake_service.intake_binder_source(
        binder_dir=demo_binder, file_name="tour_dates.md",
        content_bytes=b"# Tour dates\n\nPerth rehearsal: 12 December.\n",
        doc_id="tour_dates",
    )
    binder_engine.attach_source_to_binder(
        binder_id="tour-planning", doc_id=tour["doc_id"], file_name=tour["file_name"],
        source_sha256=tour["source_sha256"], markdown_path=tour["markdown_path"],
        original_path=tour["original_path"],
    )
    data = binder_engine.get_binder("tour-planning")
    binder_engine.update_draft("tour-planning", "# Tour Planning\n\nPerth rehearsal.\n", data["draft_sha256"])
    current = binder_engine.accept_edition("tour-planning")
    # A synthetic earlier edition references a commit absent from the disposable store.
    missing_pin = {
        **current["output_pins"][0],
        "reference_id": "edition_output:tour-planning:0",
        "revision": "00000000-0000-7000-8000-000000000000",
    }
    earlier = demo_binder / "editions" / "edition_0.manifest.json"
    earlier.write_text(json.dumps({
        "binder_id": "tour-planning", "edition": 0, "sha256": current["sha256"],
        "output_pins": [missing_pin],
    }), encoding="utf-8")
    public = Path(os.environ["UDOS_PUBLIC_ROOT"])
    for path, title, body in (
        ("doc-sites/reference-library.md", "Reference Library",
         "Search titles, citations and extracts. Use Binder and Reference type to narrow the catalogue. "
         "Opening a result verifies its stored revision before displaying a preview."),
        ("doc-sites/teletext-reader.md", "Teletext navigation",
         "Enter three digits to open a page. Use F1 to F4 for the coloured links. "
         "Controls opens the keypad, and Back returns to the previous page."),
        ("global-knowledge/archives/pinned-revisions.md", "Pinned revisions",
         "A pin identifies an immutable revision and its payload digest. A working file can change "
         "after acceptance while the accepted edition still points to the earlier bytes."),
        ("global-knowledge/archives/edition-receipts.md", "Edition receipts",
         "A publication receipt identifies the accepted edition and its output digest. "
         "Verify the receipt when comparing a publication with the archived edition."),
        ("learning/read-a-source.md", "Read an archived source",
         "Open the Reference Library, choose Baby Shark and filter to Source. Search for tickets. "
         "Open tickets.jsonl and compare the preview with its revision and SHA-256."),
        ("learning/compare-editions.md", "Compare two editions",
         "In the Reference Library choose Tour Planning and set the type to Edition. Open the "
         "current edition and compare it with the earlier entry whose stored revision is unavailable."),
    ):
        target = public / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
print("seeded edition", manifest["edition"], "pins", len(manifest["source_pins"]))
print("receipt", receipt["receipt_id"][:16], "output", receipt["output_sha256"][:12])
PY

# 2. Start the real backend and wait for its health route.
cd "$ROOT/backend" || exit 1
"$PY" -m app --port "$PORT" > "$TMP/server.log" 2>&1 &
SERVER=$!
cleanup() { kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; }
trap cleanup EXIT

READY=0
for _ in $(seq 1 40); do
  if curl -fsS -m 2 "http://127.0.0.1:$PORT/api/health" > /dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 0.5
done
if [ "$READY" -ne 1 ]; then
  echo "SERVER NOT READY" >&2
  tail -20 "$TMP/server.log" >&2
  exit 1
fi
echo "health: $(curl -sS -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/health")"

# 3. Exercise the reference routes.
curl -sS -m 15 -X POST "http://127.0.0.1:$PORT/api/library/references/rebuild" \
  -o "$TMP/rebuild.json" -w 'rebuild=%{http_code}\n'
curl -sS -m 10 "http://127.0.0.1:$PORT/api/library/references/search?q=baby" \
  -o "$TMP/search.json" -w 'search=%{http_code}\n'
curl -sS -m 10 \
  "http://127.0.0.1:$PORT/api/library/references/search?q=&kind=edition_output&limit=5" \
  -o "$TMP/filtered.json" -w 'filtered=%{http_code}\n'
FIRST=$("$PY" -c "import json;print(json.load(open('$TMP/search.json'))['results'][0]['reference_id'])")
curl -sS -m 10 --get --data-urlencode "id=$FIRST" \
  "http://127.0.0.1:$PORT/api/library/references/resolve" \
  -o "$TMP/resolve.json" -w 'resolve=%{http_code}\n'

"$PY" - "$TMP" <<'PY'
import json
import sys
from pathlib import Path

tmp = Path(sys.argv[1])
rebuild = json.loads((tmp / "rebuild.json").read_text())
search = json.loads((tmp / "search.json").read_text())
filtered = json.loads((tmp / "filtered.json").read_text())
resolve = json.loads((tmp / "resolve.json").read_text())
print("rebuild:", json.dumps({k: rebuild[k] for k in ("entries", "kinds", "states", "db_bytes")}))
print(
    "search:", search["count"], "results; first:",
    search["results"][0]["reference_id"], "|", search["results"][0]["state"],
)
print("filtered:", filtered["count"], "of kind", filtered["filters"]["kind"])
print("resolve:", resolve["reference_id"], "->", resolve["state"], "verified:", resolve["verified"])
PY
if [[ "${2:-}" == "--serve" ]]; then
  echo "Reference demo backend ready on http://127.0.0.1:$PORT"
  wait "$SERVER"
fi
echo "server log tail:"
tail -4 "$TMP/server.log"
