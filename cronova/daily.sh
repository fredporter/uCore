#!/usr/bin/env bash
# uCore Daily Cronova Schedule
# Runs at 03:00 UTC daily
# Processes global-knowledge topics, formats markdown, generates feeds,
# and ensures privacy compliance before any model interaction.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="/Users/fredbook/Code"
CONTACTS="$ROOT/Contacts.md"
INDEX="$ROOT/topic_index.json"
LOG_FILE="$ROOT/cronova.log"

# Ensure required directories exist
mkdir -p "$ROOT/scripts"
mkdir -p "$ROOT/global-knowledge/processed"

# ── 1. Refresh topic index ──
echo "[$(date -u)] Refreshing topic index..." | tee -a "$LOG_FILE"
python3 "$ROOT/scripts/tag_indexer.py" \
    --root "$ROOT/vault" \
    --root "$ROOT/shared" \
    --root "$ROOT/archive" \
    --root "$ROOT/spool" \
    --contacts "$CONTACTS" \
    --output "$INDEX" >> "$LOG_FILE" 2>&1

echo "  ✅ Topic index refreshed ($(wc -l < "$INDEX") topics mapped)" | tee -a "$LOG_FILE"

# ── 2. Identify changed/new topics since last run ──
# Use mtime comparison or a simple state file
STATE_FILE="$ROOT/.cronova_state.json"
if [ ! -f "$STATE_FILE" ]; then
    echo "[$(date -u)] First run: indexing all topics..." | tee -a "$LOG_FILE"
    python3 -c "
import json
idx = json.load(open('$INDEX'))
open('$STATE_FILE', 'w').write(json.dumps({k: v for k, v in idx['topics'].items()}))
"
    CHANGED_TOPICS=""
else
    PREV=$(python3 -c "import json; print(json.dumps(json.load(open('$STATE_FILE')).keys()))")
    CURR=$(python3 -c "import json; idx=json.load(open('$INDEX')); print(json.dumps(list(idx['topics'].keys())))")
    # Simple diff: topics in current but not in previous
    CHANGED_TOPICS=$(python3 -c "
import json, sys
prev = set(json.loads('''$PREV'''))
curr = set(json.loads('''$CURR'''))
new = curr - prev
print('\n'.join(sorted(new))) if new else ''
")
fi

echo "[$(date -u)] Changed topics: ${CHANGED_TOPICS:-none}" | tee -a "$LOG_FILE"

# ── 3. Process each changed topic ──
if [ -n "$CHANGED_TOPICS" ]; then
    for TOPIC in $CHANGED_TOPICS; do
        echo "[$(date -u)] Processing topic: $TOPIC" | tee -a "$LOG_FILE"

        # 3a. Summarise markdown files for this topic using local Ollama
        echo "  Summarising markdown files..." | tee -a "$LOG_FILE"
        python3 "$ROOT/scripts/summarise.py" \
            --topic "$TOPIC" \
            --contacts "$CONTACTS" \
            --output "$ROOT/global-knowledge/processed/${TOPIC//\//_}_summary.md" \
            >> "$LOG_FILE" 2>&1

        echo "  ✅ Summary generated" | tee -a "$LOG_FILE"

        # 3b. Format lists to consistent GFM
        echo "  Formatting lists..." | tee -a "$LOG_FILE"
        find "$ROOT" -name "*.md" -path "*/global-knowledge/*" \
            -exec bash "$ROOT/scripts/format_lists.py" --topic "$TOPIC" --contacts "$CONTACTS" {} \; \
            >> "$LOG_FILE" 2>&1
        echo "  ✅ Lists formatted" | tee -a "$LOG_FILE"

        # 3c. Make TODO items from actionable content
        echo "  Generating TODOs..." | tee -a "$LOG_FILE"
        find "$ROOT" -name "*.md" -path "*/global-knowledge/*" \
            -exec bash "$ROOT/scripts/make_todo.py" --topic "$TOPIC" --contacts "$CONTACTS" {} \; \
            >> "$LOG_FILE" 2>&1
        echo "  ✅ TODOs generated" | tee -a "$LOG_FILE"

        # 3d. Scrape any HTML to markdown
        echo "  Converting HTML to markdown..." | tee -a "$LOG_FILE"
        find "$ROOT" -name "*.md" -path "*/global-knowledge/*" \
            -exec python3 "$ROOT/scripts/html2md.py" {} \; \
            >> "$LOG_FILE" 2>&1
        echo "  ✅ HTML converted" | tee -a "$LOG_FILE"
    done
fi

# ── 4. Generate public feed (scrubbed, public-only content) ──
echo "[$(date -u)] Generating public feed..." | tee -a "$LOG_FILE"
python3 "$ROOT/scripts/generate_feed.py" \
    --root "$ROOT/vault" \
    --contacts "$CONTACTS" \
    --output "$ROOT/global-knowledge/feed.md" \
    >> "$LOG_FILE" 2>&1

echo "  ✅ Feed generated" | tee -a "$LOG_FILE"

# ── 5. Post-run notification (snackbar) ──
if command -v osascript &>/dev/null; then
    TASKS=$(grep -c "✅" "$LOG_FILE" 2>/dev/null || echo 0)
    osascript -e "
        display notification \"Cronova daily run completed: $TASKS tasks processed\" 
        with title \"uCore Bot\"
    " 2>/dev/null || true
fi

echo "[$(date -u)] Daily cronova run finished successfully" | tee -a "$LOG_FILE"
exit 0