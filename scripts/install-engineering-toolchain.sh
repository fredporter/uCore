#!/bin/bash
# Compatibility entry point for existing uCore setup instructions.
set -euo pipefail

workspace="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
installer="$workspace/uEngineering/scripts/install-engineering-toolchain.sh"
if [[ ! -f "$installer" ]]; then
    echo "The engineering toolchain installer requires the sibling uEngineering checkout." >&2
    exit 1
fi
exec /bin/bash "$installer" "$@"
