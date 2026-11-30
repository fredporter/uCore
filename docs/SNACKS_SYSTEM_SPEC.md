> **Canonical version:** `/Users/fredbook/Code/uDocs/surfaces/snackbar.md`
> This repo copy is kept for local reference; edits should be made in uDocs.

# Snacks System Spec (macOS + AI + Markdown)

Date: 2026-06-21
Status: Implemented in uCore backend

## Objective

Restore and modernize the original macOS tray snacks workflow with:
- Core Apple snacks
- Apple Intelligence shortcut-based snack
- Markdown snack backed by markdown-it
- Unified spool logging to replies.jsonl

## Implemented Endpoints

- GET /api/snacks/system
- GET /api/snacks/system/badges
- POST /api/snacks/system/{snack_id}/run

Existing queue endpoints remain intact under /api/snacks for orchestration workflows.

## Snack Catalog

1. reminders (badge, 30s)
2. mail-vip (badge, 60s)
3. contacts-vip (badge, 300s)
4. notes (action)
5. calendar (action)
6. permissions-helper (action)
7. apple-intelligence (multi-action)
- summarise
- rewrite-professional
- compose
8. markdown-tools (multi-action)
- format
- to-html
- validate

## Execution Model

System snacks run from backend/app/menu/system_snacks.py.

- Apple app actions use osascript/open.
- Apple Intelligence uses the shortcuts CLI.
- Markdown actions use backend/tools/markdown_snack/markdown-snack.js.

## Spooling and Audit

Every run appends a JSON line to:
- ~/.local/share/snackmachine/replies.jsonl

Payload includes timestamp, snack_id, action, status, and result or error.

## Tray Menu Integration

backend/app/menu/unified_menu_simple.py now:
- loads snacks from /api/snacks/system
- loads live badge values from /api/snacks/system/badges
- executes system snack actions via /api/snacks/system/{id}/run
- renders multi-action submenu entries

**Note**: Snack management is available in Snackbar (`http://localhost:5175/snackbar?tab=snacks`).

## Dependencies

Markdown snack Node dependency:
- backend/tools/markdown_snack/package.json
- dependency: markdown-it

Install once:

```bash
cd /Users/fredbook/Code/uCore/backend/tools/markdown_snack
npm install
```

## Notes

1. Apple Intelligence requires user-created Shortcuts with expected names.
2. Contacts VIP logic currently uses note text heuristic for VIP.
3. If shortcuts or node are missing, endpoint returns a structured error and spools it.

## Worked examples for local intake and archiving

These examples describe proposed Snack workflows. uCore presents scope, status
and receipts. uFlow owns execution and source-action grants. The local Vault
preserves revisions, while Feed provides a rebuildable view for discovery.
See the [Vault preservation and platform sync plan](plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md).

### Update the FST Sales Tracker from Inbox exports

1. Capture the original Meta Ads and Flicket exports in the local Vault before
   transforming them. Record the account, original filename, provider or
   delivery ID when available, export timestamp, reporting window, timezone,
   currency and SHA-256 of the original bytes. Use a stable account-scoped
   source ID where the provider supplies one. Identical deliveries reuse
   stored bytes while retaining their own provenance. A changed export gets a
   new revision.
2. Reconcile the newest export against earlier revisions only over the dates
   and account scope it actually covers. For Meta, group by report date,
   account and production, use campaign IDs when available, and preserve the
   explicit allocation of shared spend. For Flicket, validate unique order
   numbers, group completed orders by purchase date and production, count
   active admission tickets, and sum exported admission face value for daily
   gross. Record refunds separately and keep the official season-report
   totals pinned to their report date. Missing account coverage stays unknown.
   Flag the latest day as partial when the export is an intraday snapshot.
3. Stage a keyed update and show a diff for revised dates and added dates.
   Validate totals in cents, explain changes in overlapping data, and check
   named sheet ranges and formulas before writing. Read the affected rows and
   dashboard totals back before recording success. A retry with the same
   source hashes, recipe version and destination should resume verification
   or reconcile the same keys without appending duplicate rows.
4. Record the source revision pins, recipe version, date cutoff, coverage,
   edited ranges and verified totals in a receipt. For the 30 November 2026
   run, the Meta export revised 26–27 November and the Flicket order export
   refreshed 27 November. The new dates, 28–30 November, showed 423 tickets,
   A$16,849.45 in gross ticket sales and A$7,643.94 in recorded Meta spend.
   Dolly and ABBA had partial Meta account coverage for those three days.
   A Binder edition can pin the inputs and the result so a later correction
   leaves the earlier figures reproducible.

### Capture an export from Feed or email

A monitoring Snack can discover a report link in Feed or an attachment in a
scoped mailbox. Record the feed item or message ID and the attachment ID or
source URL, then fetch the authorized payload. For mail archiving, preserve the
full message and attachments as supplied by the provider. Record unavailable,
expired or partial captures in the run receipt. A Feed excerpt or message
preview can drive discovery, but a complete capture is required before source
cleanup.

When the same CSV arrives by email and is also downloaded into Inbox, link
both deliveries to the same verified payload within the Vault. If the provider
reissues the CSV under the same filename with corrected values, retain both
revisions and process the correction through the same reconciliation step.
Feed and its indexes can be rebuilt from the Vault without keeping extra
working copies of the export.

### Reclaim source space after verified recovery

**Sync & Archive** preserves the source in the local Vault. Enable source
cleanup separately for the specific folder, mailbox or provider scope.
Deduplicate identical payloads inside that Vault and apply lossless compression
where it saves bytes. Track unique bytes stored, bytes reused, peak staging
space, recovery-copy size and source bytes actually reclaimed. Budget for
staging and restore before starting, and count Trash or provider-retained
items as occupied until space is reported as reclaimed.

Verify an independent recovery copy by restoring to a separate location and
checking the original SHA-256. Before acting, recheck that the live source is
still the exact item and revision covered by the recovery receipt, and that
the cleanup grant still permits the specific provider action. Prefer a
recoverable action where supported and record its result. If recovery cannot
be verified, the source changed, or the provider action is unavailable, keep
the source and record the reason. A verified tracker update confirms
processing. A verified recovery receipt covers preservation.
