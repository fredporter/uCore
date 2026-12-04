# H6 · Always-on CMMint drone ops, federated to Snackbar

4 December 2026 · uCore Engineering round `f19c4`

Two runtimes, one contract. Snackbar is the macOS runtime; a CMMint box is an
always-on drone running the same uCore with `UCORE_HOST_ROLE=drone`. Cronova stays a
host-local supervisor and is never a service reached through Snackbar.

Nothing here was rebuilt. Scope work landed in `21426cb`, the shadow window in
b4e21, the probe and the Routines block in earlier Cronova milestones. This round
adds the four things that were missing: an ownership ledger, a recorded transport,
a fleet panel, and the drone document.

## Item 1 — Ownership resolves to exactly one host

`installation.py` now separates the two jobs the b4e21 key was doing:

| Function | Shape | Job |
| --- | --- | --- |
| `day_key(job, day)` | `backup:2026-12-01` | The row identity: the scope in which only one host may own |
| `owner_key(job, day, host=…)` | `<install>:<host>:<job>:<day>` | The receipt label that names the owning host |
| `owner_key(job, day)` | `<install>:<job>:<day>` | **Unchanged default**, so every existing caller holds |
| `host_id()` | `<install>#<role>` | The owner identity: a cloned install id cannot merge laptop and drone |

`backend/app/services/host_ledger.py` makes "one owner per job-day" a sqlite primary
key rather than a convention: `INSERT … ON CONFLICT(job_id, day) DO NOTHING`, then
read back the incumbent — the same shape `timing.claim_due` already uses.

* first host → `admitted=True`
* second host → `admitted=False`, `owner=<first host>`: it cannot admit the same job-day
* the same host again → `admitted=False`, `owner=itself`: a re-attach, not a duplicate

Wired in one place: `MaintenanceScheduler._execute_job` asks the ledger before
`run_skill_by_id`. A refusal returns `{"outcome": "held-overseas", "owner": …}` and is
recorded under `state["claims"]`; the existing `lost` day-key machinery is untouched,
and a manual run stays an operator decision rather than a replay.

`maintenance_shadow.evaluate(owner=…, host=…)` projects a job another host owns as
`ineligible-here` with reason `owned by <host>`. No new verdict was invented:
`ineligible-here` is already excluded from disagreements, which is exactly the card's
rule that "a laptop asleep is not a failure".

## Item 2 — Transport, chosen and recorded

`UCORE_FEDERATION_TRANSPORT` ∈ `loopback` (default) | `tailnet` | `wireguard` |
`cronova-auth`. Unknown values are refused, not defaulted. `federation_record()`
reports `{transport, requires_auth, source, doctrine}` on `/api/system/ops` and
`/api/system/hosts`, and `loopback_only` is derived from it rather than hardcoded.

This is the one existing guarantee that changed, and it was the decision taken
before starting: **`enforce_loopback` is tightened**. A non-loopback bind now needs
`UCORE_ALLOW_REMOTE=1` *and* a named remote transport, because consent says "I mean
it", not "it is confined".

`cronova_probe.validate_base_url(transport=…)` accepts a non-loopback console only
under a named transport *and* only inside a private overlay (10/8, 172.16/12,
192.168/16, 100.64/10, fd00::/8). A public address is refused under every transport.
An unauthenticated console off loopback is `degraded`, never `up`; on loopback the
same finding stays a note. Cronova itself stays host-local (`UCORE_CRONOVA_URL` is
loopback on each host).

## Item 3 — Snackbar as operator client

`GET /api/system/hosts` (`ucore.hosts/1`) emits the **local** row first, built by
`_local_ops_row()` from the same `_local_ops_payload()` that `/api/system/ops`
returns, so there is one projection and not two. Peer rows come from
`host_fleet.snapshot()`: `$UDOS_HOME/config/hosts.json`, a 2 s `aiohttp` bound,
never raising, cached under `$UDOS_HOME/runtime/hosts/<host>.json`.

With the default `loopback` transport **no network I/O happens**: peers are skipped
and the endpoint returns the local row. That keeps `/api/system/ops` semantics intact
and means a normal Mac makes no federated request at all.

`SnackbarHostsPanel.vue` is mounted in the existing Routines tab above
`<CronovaSupervisor />`. One `<select>` host selector; verdicts as the contract
names them (`agrees`, `owner-lagging`, `blocked`, `ineligible-here`); claimed jobs
named by owner (`backup owned by cmmint-drone#drone`); the Cronova probe line; the
receipts line; an "as of …" age line. An offline host shows `Stale — as of … (30 min
ago); showing the last good row.` **Stale shows its age; nothing blocks.** No button,
no POST, no link: `SnackbarSurface.vue` and `UCodeSurface.vue` were not touched and
no tab was added.

## Item 4 — Popcorn: same four items, per-host down count

`cronova_probe.host_service_entry(row)` emits `ucore-<host>` in the shape
`load_service_registry` reads, with **no `restart` key** for the same reason
`service_entry` has none. `config/service-registry.example.yaml` carries commented
per-host entries, so the existing Services Health item lists each host and
`downServices.length` becomes the down count. `popcorn_menu.FIELDS` is untouched —
four ids, no fifth, no trigger path.

Stated limitation: the item reads the operator-owned YAML, so per-host rows appear
once the operator adds the stanzas. The code provides the stanza; it does not write
the registry.

## Item 5 — Drone install, uninstall and rollback

`docs/DRONE_INSTALL.md`: Depot media (four pinned artifacts with their SHA-256),
drone runtime variables, the three systemd units the platform maintainer owns, the
Mac launchd path, uninstall that keeps `$UDOS_HOME` and records the journal receipt,
and rollback that releases the drone's day-key claims. `test_drone_install_doc.py`
reads the document and checks every named artifact against `depot_manifest.json`,
so "documented and pinned" is falsifiable rather than prose.

## Checks

```bash
./.venv/bin/python -m pytest -q \
  backend/tests/test_host_ledger.py backend/tests/test_host_fleet.py \
  backend/tests/test_installation.py backend/tests/test_cronova_probe.py \
  backend/tests/test_maintenance_shadow.py backend/tests/test_maintenance_shadow_api.py \
  backend/tests/test_maintenance_scheduler.py backend/tests/test_popcorn_menu_contract.py \
  backend/tests/test_drone_install_doc.py
./.venv/bin/python -m pytest -q backend/tests
cd frontend-vue && npm run type-check && npm run test
cd frontend-vue && npm run audit:actions
python3 scripts/check_home_path_policy.py
```

The acceptance test is
`test_host_ledger.py::test_two_hosts_cannot_both_admit_the_same_job_day`, with the
same-host re-attach, the different-day and the second-job cases beside it.
`SnackbarHostsPanel.test.ts` covers empty, healthy, lagging, ineligible and offline,
and every case asserts `findAll('button')` is empty.

## What this round does not do

No trigger path was added anywhere. Cronova still has no restart adapter (milestone 4
owns drain, cancel and rollback). The ledger does not gate `admit_timed_occurrences()`
— timing already has its own idempotent occurrence ledger, and sharing one would
conflate two different guarantees. The shadow window's clearance remains an operator
decision, per the b4e21 handover.

## The generated action inventory was not committed

`npm run audit:actions` ran and reported `{"controls":1136,"missing":0,
"unresolvedHandlers":[]}` — so this round added no control and left no handler
dangling. The panel has no button, no link and no handler; its only interactive
element is a `<select>`.

Regenerating `docs/plans/UI_ACTION_INVENTORY.tsv` rewrote 944 lines, and the churn is
**pre-existing drift, not this round**: for example `AppShell.vue:46-47`
(`OfficeFileActions`) exists in the source and was never in the committed inventory.
Committing that would bury a one-panel change under unrelated line-number shifts, so
the file was reverted. Refreshing the inventory belongs in its own commit, where the
reviewer can see only the drift.
