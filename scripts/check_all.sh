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
PY=backend/.venv/bin/python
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
step "TCC hygiene (venvs, shims, npx, uv tools)" python3 scripts/check_tcc_hygiene.py
step "depot coverage (pins, capsules, lanes, host tools)" python3 scripts/depot_coverage.py
step "depot reconcile (no undeclared files)" python3 scripts/depot_reconcile.py
step "device dataset (schema, rungs, no identifiers)" python3 scripts/device_capabilities.py
step "canon index matches the corpus (hashes)" python3 ~/Code/global-knowledge/bin/build_index.py --check
step "published canon matches its manifest" python3 ~/Code/global-knowledge/bin/publish_canon.py --verify
step "knowledge doctrine (generated drift, brand-as-subject, primitive routing)" python3 scripts/knowledge_lint.py
step "connection capability matrix matches the adapters" python3 scripts/check_connection_capability_matrix.py --check
step "extension register matches the manifests" python3 scripts/check_extension_register.py
step "documentation guides and redirects resolve" python3 scripts/check_documentation_guides.py
step "uKnowledge index matches disk (content hashes)" backend/.venv/bin/python scripts/knowledge_index_check.py
step "device docs match the capability dataset" python3 ~/Code/global-knowledge/bin/generate_device_docs.py --check
step "software library matches its sources" python3 ~/Code/global-knowledge/bin/build_software_library.py --check
step "software library doc matches the dataset" python3 ~/Code/global-knowledge/bin/generate_library_docs.py --check
step "depot drill (offline restore of every artifact)" python3 scripts/depot_drill.py
step "shadow window accruing daily receipts" backend/.venv/bin/python scripts/shadow_window_check.py
step "local models healthy (skipped when ollama is absent)" bash -c 'command -v ollama >/dev/null || { echo "  ollama not installed; skipped"; exit 0; }; backend/.venv/bin/python scripts/ollama_health.py --no-write'
step "tcc hygiene (macOS TCC) validate venvs, broken symlinks, npx cache size, undeclared uv tools"
python3 scripts/check_tcc_hygiene.py
step "cronova and ops tests" \
  "$PY" -m pytest -q \
  backend/tests/test_cronova_probe.py \
  backend/tests/test_cronova_dags.py \
  backend/tests/test_cronova_qualify.py \
  backend/tests/test_installation.py \
  backend/tests/test_host_ledger.py \
  backend/tests/test_host_fleet.py \
  backend/tests/test_maintenance_shadow.py \
  backend/tests/test_cutover_window.py \
  backend/tests/test_shadow_window_check.py \
  backend/tests/test_writing_assist.py \
  backend/tests/test_prose_skills.py \
  backend/tests/test_ollama_health.py \
  backend/tests/test_maintenance_shadow_api.py \
  backend/tests/test_maintenance_scheduler.py \
  backend/tests/test_timing.py \
  backend/tests/test_observation_intake.py \
  backend/tests/test_depot_coverage.py \
  backend/tests/test_knowledge_lint.py \
  backend/tests/test_device_capabilities.py \
  backend/tests/test_device_capture.py \
  backend/tests/test_device_observe.py \
  backend/tests/test_device_bind.py \
  backend/tests/test_device_research.py \
  backend/tests/test_device_curate.py \
  backend/tests/test_software_library.py \
  backend/tests/test_library_index_content.py \
  backend/tests/test_vault_sync.py \
  backend/tests/test_canon_publish.py \
  backend/tests/test_depot_adopt.py \
  backend/tests/test_depot_reconcile.py \
  backend/tests/test_drone_install_doc.py \
  backend/tests/test_device_verify.py

printf '\n'
if [ "$status" -eq 0 ]; then
  printf 'all checks passed\n'
else
  printf 'checks FAILED\n'
fi
exit "$status"
