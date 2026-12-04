# Cronova cutover gate — the window is not clean, so 4b cannot start

4 December 2026 · uCore Engineering · macOS arm64 (`macbook.local-arm64-af6f24a3`)

Card **H4b · Cronova cutover: one dispatcher, idempotency key, rollback** asks for a
cutover, an idempotency key and a proven rollback. All three rest on the seven-night
shadow window being clean. It is not: the window is four nights old and it recorded
**749 owner-lagging job verdicts** across two days. Items 1–4 of the card were therefore
not started, and this round delivers the blocked path plus the one change that makes the
precondition executable.

## The gate, measured

`maintenance_shadow.summarise()` over `$UDOS_HOME/runtime/shadow`, read-only.

| Requirement | Reading | Verdict |
| --- | --- | --- |
| 7 nights observed | `days: 4`, window `2026-12-01`, eligible `2026-12-07`, today `2026-12-04` | **fail** |
| zero `owner-lagging` | 4 ticks on `2026-12-03` + 115 ticks / 745 verdicts on `2026-12-04` → **749** | **fail** |
| zero `owner-ahead` | 0 | pass |
| fresh receipts | last receipt `2026-12-04T12:07Z`, `stale: false` | pass |
| no identity drift | one identity, `macbook.local-arm64-af6f24a3` | pass |

Per-job verdicts on 4 December (115 ticks): `backup` 111, `vault_sync` 87,
`tasker_sync` 85, `docs_mirror_sync` 85, `brain_sync` 85, `clipboard_maintenance` 73,
`spool_prune` 73, `flow_dedupe` 73, `spool_compact` 73 — 745, plus 4 `flow_dedupe`
ticks on 3 December. 668 / 1,426 / 1,432 / 1,219 ticks were written on the four days,
so the supervisor was running; the days are not empty.

## The stall, to the second

| Moment (AWST) | Receipt day | What the receipts say |
| --- | --- | --- |
| 2026-12-04 03:05:57 | 12-04 | first `owner-lagging` tick: `backup` is past its 03:00 due time with no run |
| 04:07:22 → 04:50:34 | 12-04 | the lag set grows as each due time passes — `vault_sync` at 04:07:22, `tasker_sync`/`docs_mirror_sync`/`brain_sync` at 04:24:40, then `clipboard_maintenance`/`spool_prune`/`flow_dedupe`/`spool_compact` at 04:50:34 — so each one-minute tick carries 1 to 9 lagging jobs, 115 ticks in total |
| 2026-12-04 07:31:36 | 12-04 | every job's `last_success` lands on this single timestamp — one catch-up burst |
| 07:32:45 | 12-04 | last lagging tick |
| 07:33:10 | 12-04 | first clean tick |

Throughout that window the receipts carry `paused: false` and `owner: inproc`, and the
server was answering shadow projections the whole time. So this is not a sleeping laptop
(the projection ran) and not a paused scheduler (the projection said otherwise): the
incumbent in-process owner was alive, was asked, and executed *nothing* for four and a
half hours after the due time. That is the exact failure class the window exists to
detect, and its cause is **not** established here.

## Why 4b cannot start

- Items 1–4 presuppose a clean window: the idempotency key and the single dispatcher
  are only provably safe because the window showed the incumbent agreeing with itself.
- Item 3's rollback proof and item 4's drill both presuppose a *completed* cutover, so
  they cannot precede it.
- The cutover would move ownership to Cronova while the incumbent is demonstrably
  unreliable. A key would then hide the duplicate rather than prove there is none, and
  the first incident after cutover would have two candidate causes instead of one.

## Two ways the window clears — an operator decision

1. **Let the dirty days roll out.** `summarise()` reads the last seven receipt files, so
   the window is clean again once both dirty days leave it: earliest **2026-12-12**
   (12-03 and 12-04 out of the last seven). No archive, no reset, nothing to justify.
2. **Archive and restart the baseline.** Move the receipts aside with a manifest and
   restart, following the 1 December precedent. Only defensible *after* the stall is
   fixed, or the fresh baseline will record the same failure.

Either way the incumbent's four-and-a-half-hour stall needs its own repair card: this
window cannot clear by waiting if the owner keeps doing it.

## What this round changed

| File | Change |
| --- | --- |
| `scripts/shadow_window_check.py` | `check(require_clean=...)`; `--require-clean` turns "not clean" and identity drift into problems and exits 1. The default path is unchanged, so `check_all.sh` keeps reporting a merely incomplete window as accruing |
| `backend/app/services/maintenance_shadow.py` | `summarise()` reports `disagreements_total` next to the capped 50-item list, and `cutover_ready()` uses it — the reason now reads "749 disagreement(s)" instead of "50" |
| `backend/tests/test_shadow_window_check.py` *(new)* | a dirty window is `ok` by default and fails `--require-clean` naming the true total; a clean complete window passes both; drift only blocks the strict check; a stalled window fails either way; the CLI exit code is pinned |
| `backend/tests/test_maintenance_shadow.py` | the total is asserted past the 50-item payload cap |
| `scripts/check_all.sh` | the new test file joins the `cronova and ops tests` step |

Before: `python3 scripts/shadow_window_check.py` exited **0** over a window holding 749
recorded disagreements, and printed "window accruing" — which is how a round could start
on a dirty window by reading a green line. After:

```
$ ./.venv/bin/python scripts/shadow_window_check.py --require-clean
4 of 7 night(s) observed · last 2026-12-04 · today received
  window 2026-12-01 → eligible 2026-12-07
  disagreements 749 · NOT clean
  749 owner disagreement(s) recorded: the window is not clean (the cutover gate requires
  zero owner-lagging and zero owner-ahead)
  window NOT CLEAN: the cutover gate cannot open
exit=1
```

The plain invocation still exits 0 and still says "window accruing", because a window
that is merely young is not a failure — it is a window that has not finished. The card's
precondition is now the flag, not a judgement about a colour.

## What was not touched

No dispatcher, no `scheduler.owner` flag, no idempotency ledger, no retirement of
`ucore_maintenance_shadow` or the `maintenance_shadow` projection — all of it belongs to
4b, which starts when the gate is clean. `src/surfaces/ucode/UCodeSurface.vue` was not
edited and no UI changed.
