# Apple Feed directives

Contacts notes and Notes.app pads may contain one directive per line:

```text
uCore: Project Alpha | binder=Research, tag=follow-up
Rule: Follow up | action=create-task, priority=high
```

The prefix is case-insensitive. The name must start with a letter or number and
may contain spaces, dots, underscores, and hyphens. Optional arguments follow a
pipe and are comma-separated `key=value` pairs. Invalid arguments are recorded
as Feed metadata errors and are never executed. Ingestion only creates Feed
items and reviewed proposals; directives do not grant unattended execution.

Apple status/probe endpoints never open apps. Manual Sync can request macOS
Automation permission. Scheduled sync remains paused until the user explicitly
resumes each source. WhatsApp remains planned until an export, share-sheet, or
MCP adapter is available; UI scraping is intentionally unsupported.
