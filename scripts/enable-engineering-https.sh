#!/bin/bash
# enable-engineering-https.sh — Advanced Users / Engineering
#
# Serves the same Vite dev app over a trusted local HTTPS origin so Safari will
# install the standalone web app (File -> Add to Dock). Plain-HTTP localhost is
# refused by Safari's web-app installer.
#
# Usage: bash scripts/enable-engineering-https.sh install|start|stop|status [--help]
#
# Effects: writes certificates and a log under UDOS_HOME/runtime/engineering-https
# and uses a per-user launch agent on macOS to keep the installed app available.
# The documented :5175 runtime has its own lifecycle.

set -euo pipefail

ACTION="${1:-status}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND_DIR="$REPO_ROOT/frontend-vue"
UDOS_HOME="${UDOS_HOME:-$HOME/Code/.udos}"
STATE_DIR="$UDOS_HOME/runtime/engineering-https"
PORT="${UCORE_HTTPS_PORT:-$(cat "$STATE_DIR/port" 2>/dev/null || true)}"
PORT="${PORT:-5176}"
CERT_FILE="$STATE_DIR/localhost.pem"
KEY_FILE="$STATE_DIR/localhost-key.pem"
LOG_FILE="$STATE_DIR/vite.log"
PID_FILE="$STATE_DIR/vite.pid"
PORT_FILE="$STATE_DIR/port"
LABEL="com.udos.ucore-https"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

info() { echo -e "${BLUE}[INFO]${NC}  $1"; }
ok()   { echo -e "${GREEN}[OK]${NC}    $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC}  $1"; }
err()  { echo -e "${RED}[ERROR]${NC} $1"; }

usage() {
    cat <<EOF
Local HTTPS for the standalone uCore web app — Advanced Users / Engineering

Usage: bash scripts/enable-engineering-https.sh [install|start|stop|status]

  install  Verify the install page and icons, then open Safari
  start    Ensure a trusted certificate, then serve the dev app on
           https://localhost:${UCORE_HTTPS_PORT:-5176}
  stop     Stop the instance started by this script
  status   Report certificate, trust, listener and PID state

Environment:
  UCORE_HTTPS_PORT   HTTPS port (default 5176)
  UDOS_HOME          Mutable state root (default ~/Code/.udos)
  UCORE_CERT_MIN_SECONDS  Reissue a certificate inside this window (default 604800)

Prerequisite: mkcert installed and its CA trusted (see
docs/ENGINEERING_TOOLCHAIN.md). The documented http runtime on :5175 is not
touched.
EOF
}

port_pid() {
    # lsof exits 1 when nothing is listening; `set -o pipefail` would make the
    # whole substitution fail, so the fallback is part of the helper contract.
    lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1 || true
}

certificate_valid() {
    [[ -s "$CERT_FILE" && -s "$KEY_FILE" ]] || return 1
    # Reissue rather than serve a certificate that expires within a week.
    openssl x509 -checkend "${UCORE_CERT_MIN_SECONDS:-604800}" -noout \
        -in "$CERT_FILE" >/dev/null 2>&1 || return 1
    # The installed app must be reachable as https://localhost:<port>. Capture
    # the text first: piping into `grep -q` can SIGPIPE openssl under pipefail.
    local text
    text="$(openssl x509 -noout -text -in "$CERT_FILE" 2>/dev/null || true)"
    [[ "$text" == *"DNS:localhost"* ]]
}

process_is_ours() {
    # Guard against PID reuse: only signal a Vite process that runs in this
    # checkout. Vite starts with a relative argv, so compare the working
    # directory when the absolute path is not in the command line.
    local pid="$1" command cwd
    [[ -n "$pid" ]] || return 1
    command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
    [[ "$command" == *vite* && "$command" == *"--config vite.https.config.mjs"* ]] || return 1
    if [[ "$command" == *"$FRONTEND_DIR"* ]]; then
        return 0
    fi
    cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' || true)"
    [[ "$cwd" == "$FRONTEND_DIR" ]]
}

ensure_certificate() {
    if certificate_valid; then
        ok "Certificate present and valid: $CERT_FILE"
        return 0
    fi
    if [[ -s "$CERT_FILE" || -s "$KEY_FILE" ]]; then
        warn "Existing certificate is expired, incomplete or missing localhost SANs; reissuing"
    fi
    if ! command -v mkcert >/dev/null 2>&1; then
        err "mkcert is not installed. Run: bash scripts/install-engineering-toolchain.sh"
        return 1
    fi
    mkdir -p "$STATE_DIR"
    info "Issuing a local certificate for localhost, 127.0.0.1 and ::1"
    mkcert -cert-file "$CERT_FILE" -key-file "$KEY_FILE" localhost 127.0.0.1 ::1
    ok "Certificate written to $STATE_DIR"
}

certificate_trusted() {
    if [[ "$(uname -s)" == "Darwin" ]]; then
        security verify-cert -c "$CERT_FILE" -p ssl -n localhost >/dev/null 2>&1
    else
        openssl verify -verify_hostname localhost "$CERT_FILE" >/dev/null 2>&1
    fi
}

install_assets_ready() {
    local origin="https://localhost:$PORT" ca_file="" size
    local -a options=(-fsS --connect-timeout 1 --max-time 3)
    if command -v mkcert >/dev/null 2>&1; then
        ca_file="$(mkcert -CAROOT)/rootCA.pem"
        [[ ! -f "$ca_file" ]] || options+=(--cacert "$ca_file")
    fi
    curl "${options[@]}" "$origin/" |
        python3 -c 'import sys; sys.exit("rel=\"manifest\"" not in sys.stdin.read())' || return 1
    curl "${options[@]}" "$origin/manifest.webmanifest" |
        python3 -c 'import json,sys; m=json.load(sys.stdin); sys.exit(m.get("name") != "uCore" or m.get("display") != "standalone")' || return 1
    for size in 180 192 512 1024; do
        curl "${options[@]}" "$origin/icon-$size.png" |
            python3 -c '
import struct
import sys
header = sys.stdin.buffer.read()
size = int(sys.argv[1])
sys.exit(not header.startswith(b"\x89PNG\r\n\x1a\n") or header[16:24] != struct.pack(">II", size, size))
' "$size" || return 1
    done
}

certificate_expiry() {
    [[ -s "$CERT_FILE" ]] || return 1
    openssl x509 -enddate -noout -in "$CERT_FILE" 2>/dev/null | cut -d= -f2
}


start_launch_agent() {
    mkdir -p "$(dirname "$PLIST")"
    python3 - "$PLIST" "$LABEL" "$REPO_ROOT" "$UDOS_HOME" "$PORT" "$LOG_FILE" <<'PYTHON'
import os
import plistlib
import sys

path, label, repo, home, port, log = sys.argv[1:]
config = {
    "Label": label,
    "ProgramArguments": [
        "/bin/bash", f"{repo}/scripts/enable-engineering-https.sh", "serve",
    ],
    "EnvironmentVariables": {
        "UDOS_HOME": home,
        "UCORE_HTTPS_PORT": port,
        "PATH": os.environ["PATH"],
    },
    "RunAtLoad": True,
    "KeepAlive": True,
    "StandardOutPath": log,
    "StandardErrorPath": log,
}
with open(path, "wb") as stream:
    plistlib.dump(config, stream)
PYTHON
    if ! launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
        launchctl bootstrap "$DOMAIN" "$PLIST"
    fi
}

serve() {
    cd "$FRONTEND_DIR"
    export UCORE_HTTPS_CERT="$CERT_FILE" UCORE_HTTPS_KEY="$KEY_FILE"
    export UCORE_HTTPS_PORT="$PORT" UCORE_PWA_DEV=1
    exec ./node_modules/.bin/vite --config vite.https.config.mjs
}

start_instance() {
    local existing recorded_port
    recorded_port="$(cat "$PORT_FILE" 2>/dev/null || true)"
    if [[ -n "$recorded_port" && "$recorded_port" != "$PORT" ]] &&
        [[ -n "$(lsof -nP -iTCP:"$recorded_port" -sTCP:LISTEN -t 2>/dev/null || true)" ]]; then
        err "An instance is recorded on port $recorded_port. Stop it before switching ports."
        return 1
    fi
    existing="$(port_pid)"
    if [[ -n "$existing" ]] && ! process_is_ours "$existing"; then
        err "Port $PORT is held by another process (PID $existing)."
        return 1
    fi

    ensure_certificate || return 1
    if ! certificate_trusted; then
        err "macOS or the host trust store rejected the localhost certificate. Run 'mkcert -install' and retry."
        return 1
    fi
    if [[ -n "$existing" ]]; then
        if ! install_assets_ready; then
            err "The listener on port $PORT failed the install checks. Stop it and retry."
            return 1
        fi
        echo "$existing" >"$PID_FILE"
        echo "$PORT" >"$PORT_FILE"
        ok "Already serving https://localhost:$PORT/"
        return 0
    fi

    if [[ ! -x "$FRONTEND_DIR/node_modules/.bin/vite" ]]; then
        err "Frontend dependencies are missing. Run: pnpm install"
        return 1
    fi

    info "Starting HTTPS instance on port $PORT"
    if [[ "$(uname -s)" == "Darwin" ]]; then
        start_launch_agent
    else
        nohup /bin/bash "$REPO_ROOT/scripts/enable-engineering-https.sh" serve \
            </dev/null >"$LOG_FILE" 2>&1 &
        echo $! >"$PID_FILE"
    fi
    echo "$PORT" >"$PORT_FILE"

    local attempt pid
    for attempt in $(seq 1 30); do
        pid="$(port_pid)"
        if process_is_ours "$pid" && install_assets_ready 2>>"$LOG_FILE"; then
            echo "$pid" >"$PID_FILE"
            ok "Serving https://localhost:$PORT/"
            return 0
        fi
        sleep 1
    done

    err "The install page, manifest or icons failed verification. Log: $LOG_FILE"
    tail -20 "$LOG_FILE" 2>/dev/null || true
    stop_instance || true
    return 1
}

install_app() {
    if [[ "$(uname -s)" != "Darwin" ]]; then
        err "Safari Add to Dock requires macOS."
        return 1
    fi
    start_instance || return 1
    open -a Safari "https://localhost:$PORT/" || return 1
    info "In Safari, choose File → Add to Dock, review the uCore icon, then click Add."
    info "Dock icon file: $FRONTEND_DIR/public/icon-1024.png"
    info "Keep this HTTPS instance running while using the app."
}

stop_instance() {
    if [[ "$(uname -s)" == "Darwin" && -f "$PLIST" ]]; then
        if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
            launchctl bootout "$DOMAIN/$LABEL"
        fi
        rm -f "$PLIST" "$PID_FILE" "$PORT_FILE"
        ok "Stopped HTTPS launch agent"
        return 0
    fi
    local pid recorded_port
    pid="$(port_pid)"
    recorded_port="$(cat "$PORT_FILE" 2>/dev/null || true)"
    if ! process_is_ours "$pid"; then
        [[ "$recorded_port" != "$PORT" ]] || rm -f "$PID_FILE" "$PORT_FILE"
        if [[ -n "$pid" ]]; then
            warn "Port $PORT is held by PID $pid, which this script did not start."
        else
            ok "No HTTPS instance running on port $PORT"
        fi
        return 0
    fi

    info "Stopping PID $pid"
    kill "$pid" 2>/dev/null || true
    local attempt
    for attempt in $(seq 1 10); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
    done
    if kill -0 "$pid" 2>/dev/null; then
        warn "PID $pid did not exit; inspect it before forcing"
        return 1
    fi
    [[ "$recorded_port" != "$PORT" ]] || rm -f "$PID_FILE" "$PORT_FILE"
    ok "Stopped"
}

show_status() {
    info "Engineering HTTPS — status"
    if certificate_valid; then
        ok "Certificate: $CERT_FILE"
        info "Expires: $(certificate_expiry || echo unknown)"
    elif [[ -s "$CERT_FILE" ]]; then
        warn "Certificate: $CERT_FILE (expired or missing localhost SANs)"
        info "Expires: $(certificate_expiry || echo unknown)"
    else
        warn "Certificate: not issued yet ($STATE_DIR)"
    fi
    if certificate_trusted; then ok "Certificate trust: verified"; else warn "Certificate trust: verification failed"; fi

    local pid
    # lsof exits 1 with no listener, so never let `set -o pipefail` abort status.
    pid="$(port_pid)"
    if [[ -n "$pid" ]]; then
        ok "Listener: port $PORT (PID $pid)"
        echo "    https://localhost:$PORT/engineering"
    else
        warn "Listener: port $PORT is closed"
    fi
    if [[ -f "$LOG_FILE" ]]; then info "Log: $LOG_FILE"; fi
    if [[ -d "$HOME/Applications/uCore.app" ]]; then
        info "Installed app: ~/Applications/uCore.app"
    fi
    return 0
}

case "$ACTION" in
    install) install_app ;;
    start) start_instance ;;
    serve) serve ;;
    stop) stop_instance ;;
    status) show_status ;;
    --help|-h|help) usage ;;
    *) err "Unknown action: $ACTION"; usage; exit 2 ;;
esac
