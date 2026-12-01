# Cronova milestone 1 — Depot pin and process smoke

1 December 2026 · uCore Engineering · macOS arm64 · Cronova v0.5.0

Milestone 1 of [the Cronova supervision plan](../plans/CRONOVA_RUNTIME_SUPERVISION.md):
pin the release, verify it, reinstall it offline from Depot, and prove dependency
ordering and prerequisite blocking in a disposable fixture. Nothing was installed
as a service, and no production state was touched.

## Pin

| Field | Value |
| --- | --- |
| Tag | `v0.5.0` (annotated tag object `8a708886600ddc24ab892f4162eae81a45575db8`) |
| Commit | `8e982e4a6761781da244b8f3c25468527d6ae6a4` |
| Asset | `cronova_darwin_arm64.tar.gz` |
| Upstream SHA-256 | `be95b8793e8b30de70c536276a0d5cca3352b7ffb86481a210298bfd70cc0d5c` |
| Bytes | 12,680,306 |
| Depot id | `cronova-v0.5.0-darwin-arm64` (kind `tool`, version `0.5.0`) |
| Upstream `SHA256SUMS` | matches the downloaded asset exactly |

`python3 -m sonic.cli depot verify cronova-v0.5.0-darwin-arm64 --depot ~/Code/Depot`
reports `integrity OK (SHA-256 match)`; the receipt is
`~/Code/Depot/receipts/cronova-milestone1-20261201.json`.

## Offline reinstall

The archive alone produced a working toolchain in an empty directory: `cronova`,
`cronova-executor` (unused in this milestone), `VERSION`, four example DAGs, and the
`deploy/` launchd templates. `cronova version` prints `cronova v0.5.0 darwin/arm64`.

## Fixture proofs

Disposable SQLite database, loopback-only console on an ephemeral port, in-process
executor, fixture paths for DAGs, DB, logs and projects.

| Check | Result |
| --- | --- |
| Cold start to `/readyz` 200 | **121 ms** (154 ms on a second manual run) |
| `prepare → publish` dependency | both `success`, `order.log` = `prepare`, `publish` |
| Failed prerequisite | run `failed`; `dependent` state **`upstream_failed`**, never attempted, no output file |
| Restart with existing DB | prior run history and activity still listed — metadata is durable |
| Idle RSS | 28.7 MB |
| SQLite DB after 2 runs | 156 KB |
| Task logs after 2 runs | 670 bytes |
| Service installed | **none** — `launchctl list` shows no cronova entry |

Reproduce with `python3 scripts/cronova_qualify.py --receipt <path>`. The script
asserts ordering, the blocked dependent, and the absence of a dependent run log; it
exits non-zero on any failure so a later cutover can gate on it.

## Findings that change the deployment contract

1. **The in-process executor loses running tasks on restart.** Startup states it
   plainly: `tasks die on restart; use -executor for crash recovery`. Milestone 3
   must qualify the standalone executor over its Unix socket before relying on
   restart recovery; this milestone proves metadata durability only.
2. **The console logs its own auth warning.** `authentication is DISABLED — console
   access is safe only on loopback`. Loopback binding is therefore load-bearing, not
   cosmetic, and the fixture must keep `-http 127.0.0.1:<port>`.
3. **A `cronova.key` is generated in the working directory** (connection-encryption
   key: "back this file up; losing it makes stored connection passwords unreadable").
   It is private state and belongs beside the DB under `UDOS_HOME`, not in a repo.
4. **The binary can change itself and raise privilege.** `cronova update` downloads
   and installs a release, and `cronova start|stop|restart` auto-elevate via `sudo`.
   Under a Depot pin both must be out of bounds: version changes go through the
   qualification script, and service lifecycle stays with launchd/systemd.
5. **Remote CLI needs an explicit server.** Without `CRONOVA_SERVER` the CLI reads a
   local DB in the current directory and reports `dag not found` even while a server
   is running — a confusing failure worth encoding in the adapter.
6. **The Depot manifest is an id-keyed object**, not a list; a qualification script
   that assumes a list silently finds nothing.

## Not covered here

Milestone 2 (uFlow timing wakeup and one Feed DAG through admission, receipts and
dedupe), milestone 3 (scheduler loss with executor alive, executor loss, reboot,
sleep/wake, DST, overlap, timeouts, cancellation) and milestone 4 (single dispatcher,
rollback, retirement) remain open, along with Linux amd64 qualification.

## Proposed catalogue stanza for the Wizard

`global-knowledge/datasets/distribution_catalogue.json` is Wizard-owned; this is the
entry to review, not a change already made:

```json
{
  "id": "cronova-v0.5.0-darwin-arm64",
  "name": "Cronova",
  "version": "0.5.0",
  "kind": "tool",
  "platform": "darwin-arm64",
  "source": {
    "repository": "https://github.com/zoyluoblue/cronova",
    "tag": "v0.5.0",
    "commit": "8e982e4a6761781da244b8f3c25468527d6ae6a4",
    "url": "https://github.com/zoyluoblue/cronova/releases/download/v0.5.0/cronova_darwin_arm64.tar.gz"
  },
  "sha256": "be95b8793e8b30de70c536276a0d5cca3352b7ffb86481a210298bfd70cc0d5c",
  "bytes": 12680306,
  "depot_id": "cronova-v0.5.0-darwin-arm64",
  "note": "Supervisor pilot: finite background jobs only; uFlow keeps admission and receipts."
}
```
