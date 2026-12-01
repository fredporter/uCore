#!/bin/bash
# Run the review-branch reference proof and a dedicated Vite preview together.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
BACKEND_PORT=${AV02_PORT:-8486}
export VITE_PORT=${VITE_PORT:-5176}
export VITE_UCORE_SAME_ORIGIN=1
export VITE_API_ORIGIN="http://127.0.0.1:$BACKEND_PORT"
export UCORE_CODE_ROOT=${UCORE_CODE_ROOT:-"$HOME/Code"}
export UCORE_VITE_CACHE_DIR
UCORE_VITE_CACHE_DIR=$(mktemp -d "${TMPDIR:-/tmp}/av02-vite.XXXXXX")

if [[ ! -f "$UCORE_CODE_ROOT/uCode/packages/gridcore/src/index.ts" ]]; then
  echo "Set UCORE_CODE_ROOT to the directory containing uCode/packages/gridcore." >&2
  exit 2
fi

# Job control gives each service its own process group so Ctrl-C stops both trees.
set -m
bash "$ROOT/scripts/verify_reference_routes.sh" "$BACKEND_PORT" --serve &
backend=$!
cd "$ROOT/frontend-vue"
npm run dev -- --configLoader runner &
frontend=$!
cleanup() {
  kill -- "-$frontend" "-$backend" 2>/dev/null || true
  wait "$frontend" "$backend" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Library preview: http://localhost:$VITE_PORT/library"
while kill -0 "$frontend" 2>/dev/null && kill -0 "$backend" 2>/dev/null; do
  sleep 1
done
echo "An AV-02 demo service stopped." >&2
exit 1
