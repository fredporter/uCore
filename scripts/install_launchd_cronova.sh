#!/usr/bin/env bash
# Install, remove or inspect the com.udos.* launch agents as one set.
#
# Owner: uCore Engineering. Cronova is installed next to the Snackbar menu agent and
# the uCore server, using the same label prefix, log locations and KeepAlive shape, so
# the whole runtime is one family rather than a third way of managing processes.
#
#   scripts/install_launchd_cronova.sh install
#   scripts/install_launchd_cronova.sh status
#   scripts/install_launchd_cronova.sh uninstall
#
# Two agents, not one: launchd supervises one program per job, and milestone 3 showed
# that serve and executor must be separable — with the in-process executor a scheduler
# restart destroys running work.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
AGENTS="$HOME/Library/LaunchAgents"
SOURCES="config/launchd"
UID_NUM="$(id -u)"
DOMAIN="gui/${UID_NUM}"
LABELS=(com.udos.cronova-executor com.udos.cronova)
ALL_LABELS=(com.udos.ucore-server com.udos.ucore-menu com.udos.cronova-executor com.udos.cronova)

usage() { sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; }

do_install() {
  mkdir -p "$AGENTS"
  # A manual instance would hold the port and the socket, so launchd could not bind.
  pkill -f 'cronova serve -dags' 2>/dev/null && echo "stopped a manual cronova serve"
  pkill -f 'cronova-executor -sock' 2>/dev/null && echo "stopped a manual cronova executor"
  sleep 1

  for label in "${LABELS[@]}"; do
    src="$SOURCES/$label.plist"
    [ -f "$src" ] || { echo "missing $src" >&2; return 1; }
    cp "$src" "$AGENTS/$label.plist"
    launchctl bootout "$DOMAIN/$label" 2>/dev/null
    if launchctl bootstrap "$DOMAIN" "$AGENTS/$label.plist"; then
      echo "loaded $label"
    else
      echo "FAILED to load $label" >&2
      return 1
    fi
  done

  for _ in $(seq 1 30); do
    [ -S "$HOME/Code/.udos/cronova/sock/executor.sock" ] && break
    sleep 1
  done
  for _ in $(seq 1 30); do
    curl -fsS -m 2 http://127.0.0.1:8090/readyz >/dev/null 2>&1 && break
    sleep 1
  done
  do_status
}

do_status() {
  printf '%-30s %s\n' "AGENT" "STATE"
  for label in "${ALL_LABELS[@]}"; do
    if launchctl print "$DOMAIN/$label" >/dev/null 2>&1; then
      printf '%-30s %s\n' "$label" "loaded"
    else
      printf '%-30s %s\n' "$label" "not loaded"
    fi
  done
  printf '\n'
  printf 'cronova readyz  : %s\n' "$(curl -fsS -m 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:8090/readyz 2>/dev/null || echo down)"
  printf 'cronova listener: %s\n' "$(lsof -nP -iTCP:8090 -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $9}' || echo none)"
  printf 'executor socket : %s\n' "$([ -S "$HOME/Code/.udos/cronova/sock/executor.sock" ] && echo present || echo missing)"
  printf 'uCore listener  : %s\n' "$(lsof -nP -iTCP:8484 -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $9}' || echo none)"
  printf 'shadow receipts : %s\n' "$(ls "$HOME/Code/.udos/runtime/shadow"/*.jsonl 2>/dev/null | tail -1 || echo none)"
}

do_uninstall() {
  for label in "${LABELS[@]}"; do
    launchctl bootout "$DOMAIN/$label" 2>/dev/null && echo "unloaded $label"
    rm -f "$AGENTS/$label.plist"
  done
  echo "cronova agents removed; state under \$UDOS_HOME/cronova kept"
}

case "${1:-}" in
  install) do_install ;;
  status) do_status ;;
  uninstall) do_uninstall ;;
  *) usage; exit 2 ;;
esac
