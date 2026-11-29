#!/bin/bash
# install_ucore_menu_launchd.sh - Install uCore Menu bar app launchd agent
# Usage: ./scripts/install_ucore_menu_launchd.sh [--uninstall] [--uninstall-all]

set -euo pipefail

UCORE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$UCORE_ROOT/backend"
ROOT_VENV_DIR="$UCORE_ROOT/backend/.venv"
LABEL="com.udos.ucore-menu"
PLIST_PATH="$HOME/Library/LaunchAgents/${LABEL}.plist"
RUNTIME_HOME="${UDOS_HOME:-$UCORE_ROOT/../.udos}"
LOG_DIR="$RUNTIME_HOME/logs"

usage() {
    cat <<EOF
Usage:
  scripts/install_ucore_menu_launchd.sh           Install uCore Menu launchd agent
  scripts/install_ucore_menu_launchd.sh --uninstall Remove uCore Menu launchd agent
  scripts/install_ucore_menu_launchd.sh --uninstall-all Remove all uCore launchd agents

Installs a launchd agent that runs the uCore menu bar app at login.
EOF
}

dedupe_menu_processes() {
    local keep_pid
    keep_pid="$(launchctl print "gui/$(id -u)/${LABEL}" 2>/dev/null | awk '/pid = / {print $3; exit}')"
    local pids
    pids="$(pgrep -f "app.menu.unified_menu|app.menu.unified_menu_simple" 2>/dev/null || true)"
    local count
    count="$(echo "$pids" | awk 'NF>0 {c++} END {print c+0}')"

    if [[ "$count" -le 1 ]]; then
        return
    fi

    if [[ -z "$keep_pid" ]]; then
        keep_pid="$(echo "$pids" | head -n 1)"
    fi

    while IFS= read -r pid; do
        [[ -z "$pid" ]] && continue
        if [[ "$pid" != "$keep_pid" ]]; then
            kill "$pid" 2>/dev/null || true
            echo "Killed duplicate menu process PID=$pid (keeping PID=$keep_pid)"
        fi
    done <<< "$pids"
}

UNINSTALL=0
UNINSTALL_ALL=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --uninstall)
            UNINSTALL=1
            shift
            ;;
        --uninstall-all)
            UNINSTALL_ALL=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown argument: $1"
            usage
            exit 2
            ;;
    esac
done

# Uninstall all uCore agents
if [[ "$UNINSTALL_ALL" -eq 1 ]]; then
    echo "🧹 Removing all uCore launchd agents..."
    launchctl unload "$HOME/Library/LaunchAgents/com.udos.ucore-menu.plist" 2>/dev/null || true
    launchctl unload "$HOME/Library/LaunchAgents/com.udos.ucore-server.plist" 2>/dev/null || true
    launchctl unload "$HOME/Library/LaunchAgents/com.udos.ucore-watchdog.plist" 2>/dev/null || true
    rm -f "$HOME/Library/LaunchAgents/com.udos.ucore-menu.plist"
    rm -f "$HOME/Library/LaunchAgents/com.udos.ucore-server.plist"
    rm -f "$HOME/Library/LaunchAgents/com.udos.ucore-watchdog.plist"
    dedupe_menu_processes
    echo "✅ All uCore launchd agents removed"
    exit 0
fi

# Uninstall just the menu agent
if [[ "$UNINSTALL" -eq 1 ]]; then
    echo "🧹 Removing uCore Menu launchd agent..."
    launchctl unload "$PLIST_PATH" 2>/dev/null || true
    rm -f "$PLIST_PATH"
    echo "✅ uCore Menu launchd agent removed"
    exit 0
fi

# Determine Python binary
"$ROOT_VENV_DIR/bin/python" "$UCORE_ROOT/scripts/check_backend_environment.py" || exit 1

if [[ -f "$ROOT_VENV_DIR/bin/python" ]]; then
    PYTHON_BIN="$ROOT_VENV_DIR/bin/python"
elif [[ -f "$BACKEND_DIR/.venv/bin/python" ]]; then
    PYTHON_BIN="$BACKEND_DIR/.venv/bin/python"
else
    echo "uCore backend environment missing; run locked setup" >&2
        exit 1
fi

# Ensure directories exist
mkdir -p "$(dirname "$PLIST_PATH")"
mkdir -p "$LOG_DIR"

# Create plist
cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON_BIN}</string>
    <string>-m</string>
        <string>app.menu.unified_menu_simple</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${BACKEND_DIR}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <dict>
    <key>SuccessfulExit</key>
    <false/>
  </dict>
  <key>StandardOutPath</key>
  <string>${LOG_DIR}/ucore-menu-stdout.log</string>
  <key>StandardErrorPath</key>
  <string>${LOG_DIR}/ucore-menu-stderr.log</string>
  <key>TimeOut</key>
  <integer>60</integer>
  <key>EnvironmentVariables</key>
  <dict>
    <key>UCORE_DEBUG</key>
    <string>1</string>
  </dict>
</dict>
</plist>
EOF

plutil -insert EnvironmentVariables.UDOS_HOME -string "$RUNTIME_HOME" "$PLIST_PATH"
if [[ -n "${UCORE_CLIPBOARD_DIR:-}" ]]; then
    plutil -insert EnvironmentVariables.UCORE_CLIPBOARD_DIR -string "$UCORE_CLIPBOARD_DIR" "$PLIST_PATH"
fi
if [[ -n "${UCORE_CLIPBOARD_SHORTCUT:-}" ]]; then
    plutil -insert EnvironmentVariables.UCORE_CLIPBOARD_SHORTCUT -string "$UCORE_CLIPBOARD_SHORTCUT" "$PLIST_PATH"
fi
plutil -lint "$PLIST_PATH"

# Unload existing (if any) and load new
launchctl unload "$PLIST_PATH" 2>/dev/null || true
launchctl load "$PLIST_PATH"

# One-time dedupe on install/update to avoid duplicate menu bar icons.
dedupe_menu_processes

echo "✅ Installed uCore Menu launchd agent"
echo "   Label: ${LABEL}"
echo "   Plist: ${PLIST_PATH}"
echo "   Python: ${PYTHON_BIN}"
echo ""
echo "The uCore menu will now start automatically at login."
echo "To uninstall: $0 --uninstall"
