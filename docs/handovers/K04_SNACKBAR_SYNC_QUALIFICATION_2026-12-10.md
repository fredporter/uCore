# K04 / C09 — Snackbar sync qualification handover (2026-12-10)

Card: `6efca` K04 (import key `ba42434ebf91d05f6dd5`). Scope: proof of selected-scope
local Mac app sync through the existing `SyncEngine`, truthful Snackbar status surfacing,
and a standards-based Linux file handoff (`.vcf` / `.ics` import only). Live Linux adapter
and live Google direct-cloud qualification stay deferred (see follow-ons below). Board
position recorded by the operator: K04 follows `ec4f6` (K03) and precedes `ae2f0` (K05);
coordinate Mac pilot evidence with AV-03 (`55528`) — no sibling-repo edits under this card.

## Decision gate (subtask 0, recorded 2026-12-10)

No operator answers were attached to this round, so the plan's recommended defaults are
recorded explicitly here. Where the plan said "if no disposable Mac list is offered, the
pass stops at fixture-only", that is the branch taken: **no live native records are touched
by this round**, and every `qualified` flag stays `False`.

1. **Pilot scope** — Pass 1: one Reminders list, direction `both`. Pass 1b: one Contacts
   group, pull-only. Push to a disposable native record is approved in the fixture only;
   on a real Mac it requires the operator-created disposable list from decision 2.
2. **Pilot host & cleanup** — No pilot host, disposable list/group, or cleanup owner was
   named, so the live Mac pilot (subtask 2) is **not run** in this round. It remains an
   operator-assisted follow-up: operator creates e.g. a `uCore pilot` Reminders list and
   Contacts group, grants Automation permission for Reminders/Contacts only, runs the
   round-trip in `docs/guides/CONNECT_ACCOUNTS_AND_SYNC.md`, then deletes the disposable
   list/group. Until that evidence exists, no qualification text changes (subtask 4 is
   a no-op in this round).
3. **Linux handoff subset** — Approved as planned: import-only `.vcf` (vCard subset) and
   `.ics` (`VEVENT` / `VTODO` subset; recurrence, attachments, oversize and malformed
   input rejected with explicit errors). No export, no writeback, no live adapter, no
   provider registration. The endpoint follows the Thunderbird pattern (bounded raw body)
   and is **not platform-gated** (a bounded file import is host-agnostic, like the browser
   HTML import); the panel renders on every host beside `ThunderbirdIntake`. Live
   Evolution/Thunderbird sync stays unavailable and is documented as such.
4. **Qualification wording** — Keep the global `qualified: False` and change per-collection
   limitation text only for collections with dated live evidence. This round produces
   fixture evidence only, so `capabilities.py` limitation text is **unchanged** and the
   capability matrix is not regenerated.
5. **AV-03 coordination** — Shared evidence format is this document plus
   `backend/tests/test_k04_snackbar_sync_proof.py` (redacted counts/timestamps, no personal
   record content). No edits in `uCoreMac` / `uCoreLinux` / `uCoreGoo` under this card.
   No named AV-03 counterpart was attached to this round; aligning the evidence format
   remains an open operator item before any live "Mac qualified" claim.
6. **Google stance** — Confirmed: this round runs **no live Google test**. Google stays
   "Manual only — Advanced direct cloud" in Snackbar labelling; live Google proof stays
   with K09/K13 owners.

Shared contracts preserved: Vault/uFlow authority via `SyncEngine.project()`, Unified Queue
projection semantics unchanged, one maintenance scheduler, disconnect retains local

## Evidence

### Subtask 1 — fixture proof (this round)

`backend/tests/test_k04_snackbar_sync_proof.py` drives the real `AppleAdapter` against a
fake JXA runner (in-memory Reminders/Contacts store) through the real `SyncEngine` and
`CollectionStore`. It proves: selected-scope isolation (unselected list/group never enter
the store), idempotent repeat pull, `both` round-trip with the `uCore record:` marker and
no duplicate on a third sync, competing-edit conflict → review, missing mapped remote →
error not recreate, cancel keeps imported records, disconnect retains records/replicas,
Contacts pull-only never pushes, and pulled tasks project to uFlow markdown.
Result: 8 tests green (`backend/.venv/bin/python -m pytest -q
backend/tests/test_k04_snackbar_sync_proof.py`). One defect was found and fixed first
with the failing test as regression: a locally edited record whose mapped remote had
vanished from the selected lists previously synced as `connected` and stranded the
edit; the engine now fails closed with a `Remote <kind> record missing` error, while
an unedited vanished remote stays quiet and is never recreated. Live pilot still
pending (subtask 2 below).

### Subtask 2 — live disposable Mac pilot

**Not run** (decision 2). Recorded here as pending operator-assisted evidence:

- [ ] Automation permission granted for Reminders and Contacts only.
- [ ] Selected disposable list/group pulled; counts, titles/status/dates, source links
      verified in Connections and in Vault/uFlow.
- [ ] Disposable record edited locally and natively; synced both ways; third sync shows
      no duplicate.
- [ ] Scheduled local intake enabled; one due run observed via the maintenance scheduler.
- [ ] Disconnect retains local records/replicas; disposable list/group deleted afterwards.

Forms/limitations to record when run: due-date fidelity, phones/emails append-only
behaviour, VIP group membership, any field loss — written down as limitations, not hidden.

### Subtask 5 — Linux standards handoff fixtures

`backend/tests/test_standard_handoff.py` (9 tests) and
`backend/tests/test_standard_handoff_api.py` (3 tests) cover `.vcf` and `.ics` fixture
import: records visible in the profile collection, re-import idempotent (0 new),
changed-export update in place, no-UID content-hash dedupe, recurrence/attachment/
oversize/malformed rejected, source-hint mismatch rejected, other-profile isolation.
A real Linux host proof remains blocked until an AV-04 host exists; the
endpoint/panel are host-agnostic file imports meanwhile.

### Subtask 3 — Snackbar surfacing evidence

`GET /api/snackbar/sync` now also returns `plans` (same shape as
`connections_api.state`), per-provider `capabilities`, and `counts` / `conflicts` /
`pending_exports` totals — additive, no adapter constructed
(`backend/tests/test_snackbar_sync_status.py`, 4 tests). The panel shows per-collection
plan lines, last-success counts, limitation text, conflict/pending counts, and
"Scheduled local intake · every Ns" (Apple + enabled) vs "Manual only — Advanced
direct cloud" (Google). `SnackbarSyncPanel.test.ts` (3 tests) pins the rendering and
the unchanged `POST /api/snackbar/sync {connection}` shape.

## Follow-ons (not this card)

- Live Mac pilot above → then per-collection dated limitation text (subtask 4).
- Qualified live Linux adapter (CardDAV/CalDAV/IMAP, Evolution/Thunderbird DB or D-Bus)
  after AV-03 common contract + AV-04 (`a7e78`) on a real Linux host.
- Live Google direct-cloud qualification (Advanced only) after K09/K13.
- Rollback for everything in this round: disconnect the connection (local records are
  retained); for the file handoff, imported records are ordinary profile records and can
  be removed like any other local record. No new store, scheduler, provider or auth path
  was added, so there is nothing else to roll back.

records/replicas. Explicitly not touched: `engine.py`, `apple.py`, `providers.py`,
`store.py`, `google_auth.py`, `drone.py`, `unified_queue.py`, `maintenance_scheduler.py`,
`UCodeSurface.vue`, sibling repos.
