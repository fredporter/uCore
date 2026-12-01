#!/usr/bin/env bash
# Everything that must stay true, in one command.
#
# Owner: uCore Engineering. Run before a commit that touches paths, pinned
# artifacts, scheduling or the ops surface; wire it into a pre-push hook if you
# want it enforced rather than remembered.
#
# Each step is independent so one failure does not hide the others.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
PY=.venv/bin/python
status=0

step() {
  printf '\n== %s\n' "$1"
  shift
  if "$@"; then
    printf '   ok\n'
  else
    printf '   FAILED\n'
    status=1
  fi
}

step "home path policy" python3 scripts/check_home_path_policy.py
step "depot coverage (pins, capsules, lanes, host tools)" python3 scripts/depot_coverage.py
step "depot drill (offline restore of every artifact)" python3 scripts/depot_drill.py
step "cronova and ops tests" \
  "$PY" -m pytest -q \
  backend/tests/test_cronova_probe.py \
  backend/tests/test_cronova_dags.py \
  backend/tests/test_cronova_qualify.py \
  backend/tests/test_installation.py \
  backend/tests/test_maintenance_shadow.py \
  backend/tests/test_maintenance_shadow_api.py \
  backend/tests/test_maintenance_scheduler.py \
  backend/tests/test_depot_coverage.py

printf '\n'
if [ "$status" -eq 0 ]; then
  printf 'all checks passed\n'
else
  printf 'checks FAILED\n'
fi
exit "$status"
