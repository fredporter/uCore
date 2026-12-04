# Cronova integration strategy for uDOS

1 December 2026 · Proposed Cline qualification round

Pilot Cronova as the supervisor for selected finite background jobs. Use it for
calendar wakeups, dependency ordering, execution limits and operational
diagnostics. uFlow owns schedules, grants, workflows, runs and receipts. uCore
hosts their APIs and UI. macOS launchd and Linux systemd own service lifecycle.
Cline plans, implements and reviews the integration from the shared workspace.

## Upstream fit

Cronova documents YAML DAGs, cron and interval schedules, dependency edges,
retries, timeouts, pools, run history and logs. It uses embedded SQLite and runs
tasks through host tools. The quick start uses one binary and an in-process
executor. The managed deployment adds a standalone executor over a private
Unix socket. Upstream documents recovery from scheduler restarts with that
executor. Executor loss and host reboot need their own qualification.
[Project README](https://github.com/zoyluoblue/cronova) ·
[Deployment guide](https://github.com/zoyluoblue/cronova/blob/main/docs/DEPLOY.md)

GitHub lists v0.5.0 at commit `8e982e4a6761781da244b8f3c25468527d6ae6a4`
(annotated tag `8a70888`) as the candidate. Main-branch documentation describes the
project direction. The release assets, checksum file, flags and feature behavior were
confirmed at the pinned tag in milestone 1 —
[release v0.5.0](https://github.com/zoyluoblue/cronova/releases/tag/v0.5.0),
[evidence record](../handovers/CRONOVA_MILESTONE1_2026-12-01.md).

## Replacement opportunities

| Current surface | Proposed decision and retirement test |
| --- | --- |
| uCore maintenance scheduler | Migrate one low-risk, retry-safe job first. Cronova can own its clock, ordering, pool and timeout. Keep the skill and standing grant behind uCore admission. Retire migrated timers only after live cutover and rollback drills. Inventory backup, sync and cleanup individually since their authority and replay risks differ. |
| uFlow timing loop and proposed Rust persistent-scheduler adapter | Evaluate Cronova before building a second scheduler adapter. Start with a single Cronova wakeup for the existing timing admission path. Retain uFlow calendar rules, delays, occurrence IDs and reconciliation. Replace only the migrated wakeup loop if schedule lag, sleep/wake and restart meet the contract. |
| Feed polling wrappers and dependency scripts | Consolidate fetch → validate → normalize → submit for one assigned source. One polling owner per source. Keep Huginn for sources that need its observation features. Keep UnlimitedPipe where it provides normalization or change detection. Compare results before retiring any duplicated timer or sequencing wrapper. |
| Retry loops, overlap guards and log collection | Use Cronova primitives for technical retries, per-job concurrency, timeouts and operator attempt logs after behavior matches. Preserve domain idempotency, uncertain-outcome handling and user receipts. Use the native console for diagnostics before building a second scheduler dashboard. |
| uDOS MCP and custom scheduler tooling | Keep the six-tool uDOS MCP gateway for uCore health, repositories, workflow tasks, knowledge and GridSmith. Use native Cronova MCP for scheduler diagnostics where it saves a bespoke CLI or MCP wrapper. Retire duplicate scheduler-only clients once users have equivalent access and audit evidence. |
| Cline Kanban and Engineering launchers | Keep reviewed development rounds, board and session state in Cline. Cronova supervises deployed runtime jobs. Card 2081d provides a Depot packaging precedent for the independent Cline toolchain. |
| Native services and Depot cleanup | Keep launchd/systemd for service restarts and Sonic for artifact verification, retention and removal receipts. Cronova could schedule a bounded Sonic report after the pilot. |

References for the existing boundaries include the [automation services plan](OK_ASSISTANCE_AND_LOCAL_RUNS.md#automation-services), [uDOS MCP setup](../MCP_SETUP.md) and [Binder Feed and Nuggets contract](AV02_BINDER_FEED_NUGGETS_2026-11-29.md).

## Runtime contract

1. A reviewed DAG invokes a fixed uCore entry point with a narrowly scoped
   service credential. Use an authenticated loopback endpoint or an existing
   reviewed launcher if it supports the same authority checks. Resolve
   binaries and work directories explicitly. Treat trigger input and fetched
   content as data and keep command text fixed.
2. On timer wakeup, uCore loads the current uFlow registration and derives due
   occurrences under the host clock. Preserve schedule revision, timezone,
   delay semantics and the existing missed-window, overlap and DST rules.
   Existing occurrence claims and durable admission determine the run ID.
   Return success after durable admission, reuse or recorded suppression.
3. For Feed, stage bounded fixture input, validate and normalize it, then
   submit a versioned observation under its producer identity. Carry source
   provenance and a stable observation or transition ID. uFlow selects the
   approved binding, checks the current grant and deduplicates replay. Binder
   acceptance, reference pins and publication stay within their existing
   contracts.
4. Log Cronova run and attempt IDs alongside the uFlow occurrence or transition
   ID and canonical run receipt. Retry transient transport failures with a
   bounded policy and the same identity. Keep external effects behind existing
   per-action retry and recovery rules. The timing wakeup carries its Cronova run
   id in `X-UCore-Run`; uCore bounds and validates it, records it in the
   occurrence's `cronova_run` column beside the uFlow `run_id`, and echoes it, so
   the two logs join without a second registry. A DAG cannot interpolate its own
   run id into a fixed command, so the header is supplied by the wrapper or the
   operator trigger.

One scheduler owns dispatch for each migrated registration. Qualify in shadow
mode with comparison receipts and effects disabled, then pause the previous
owner before enabling an allowlisted registration. A lost Cronova service
should appear as degraded scheduling. Manual uFlow runs and uCore startup
remain independent. Restore the previous owner explicitly on rollback using
the same occurrence ledger.

## Depot delivery and service lifecycle

- SonicScrewdriver owns Depot registration and retention. The Wizard owns
  upstream provenance in `global-knowledge/datasets/distribution_catalogue.json`.
  Register each qualified OS/architecture archive with immutable source URL,
  tag and commit, upstream SHA-256, byte count and local artifact ID. Record
  the upstream checksum reference and any available attestations. Stage only
  verified archives and run `python3 -m sonic.cli depot verify <id> --depot ~/Code/Depot`
  from `SonicScrewdriver/cli`.
- Qualify macOS arm64 first, then Linux amd64 for recycled hardware. Capture
  upstream archive and unpacked sizes and measure cold startup, idle memory,
  CPU and database/log growth. Use the existing Depot hardlink convention for
  a same-volume installer cache when needed. Use the archive directly for
  offline reinstall and retain a verified rollback archive once available.
- uCore owns the adapter and deployment contract. Platform maintainers own
  launchd/systemd definitions. Install executable files at a versioned,
  settings-resolved path under `UDOS_HOME`. Keep runtime DB, DAG projections,
  executor socket and bounded task logs there under uCore ownership. Use
  loopback API binding, authentication, private service state and host
  credential storage. Record actual paths, permissions and disk budget in
  the fixture receipt. Depot retains archives and receipts.
- Promote releases through Depot after qualification. Drain jobs and capture a
  consistent SQLite snapshot before migration. Test reinstall and rollback
  with isolated state, then activate the reviewed version. To remove, disable
  registrations, drain or cancel owned jobs, unregister service units and
  revoke tokens. Preserve durable uFlow history. Use Sonic retention for
  delivery artifact removal and its receipt.

## Transport choice

Two uCore runtimes now exist: the Snackbar Mac and an always-on CMMint drone. The
drone runs the same build with `UCORE_HOST_ROLE=drone`. Because the console ships
with authentication disabled, the old doctrine was "loopback, because
authentication is off". That doctrine inverts the moment a console leaves the host,
so the transport is now a recorded choice rather than an assumption.

| Transport | Recorded as | What confines the console |
| --- | --- | --- |
| Loopback (default) | `loopback` | The bind itself. Authentication optional. |
| Tailnet | `tailnet` | The tailnet interface (100.64/10). Auth required. |
| WireGuard | `wireguard` | The WireGuard interface (10/8, fd00::/8). Auth required. |
| Cronova auth | `cronova-auth` | An admin/viewer token on the console itself. Auth required. |

The choice is made with `UCORE_FEDERATION_TRANSPORT`, normalised to lower case, and
refused when it is not one of the four. It is reported by
`installation.federation_record()` on `/api/system/ops` (`federation`, and a
`loopback_only` flag derived from it) and on `/api/system/hosts`, and
`cronova_probe.registration_contract()` records it beside the loopback rule.

Three rules follow from the choice, and each one is enforced in code:

1. **A non-loopback bind needs consent and a transport.** `enforce_loopback`
   refuses `0.0.0.0` unless `UCORE_ALLOW_REMOTE=1` *and* a remote transport is
   named. Consent alone no longer suffices — it says "I mean it", not "it is
   confined".
2. **A remote console must sit inside a private overlay.** `cronova_probe`
   accepts a non-loopback base URL only under `tailnet`, `wireguard` or
   `cronova-auth` *and* only for an address in 10/8, 172.16/12, 192.168/16,
   100.64/10 or fd00::/8. A public hostname is refused under every transport.
3. **Authentication stops being optional.** A probe that reports
   `auth_enabled: false` off loopback is `degraded`, never `up`, with the reason
   "remote console has no authentication; the transport must confine it". On
   loopback the same finding stays a note.

Cronova itself stays host-local: `UCORE_CRONOVA_URL` is loopback on each host, and
Snackbar never reaches another host's supervisor. What federates is the read-only
uCore ops projection, not the console.

**What un-does it.** Unset `UCORE_FEDERATION_TRANSPORT`, or set it to `loopback`,
and every rule above collapses back to the single-host contract: `loopback_only`
returns `True`, `/api/system/hosts` returns one row and performs no network I/O,
and peers declared in `$UDOS_HOME/config/hosts.json` are skipped rather than read.

## Cline MCP decision

Start with CLI and uCore API verification. If Cline benefits from interactive
Cronova diagnostics, attach the verified absolute binary as a separate local
stdio MCP server using `mcp -read-only` and a dedicated viewer token injected
from credential storage. Verify the advertised tools and server-side denial of
writes. Limit diagnostic access to an instance whose DAG definitions and logs
are appropriate for that viewer. Upstream documents viewer and admin roles,
with writes requiring admin. Runtime triggers go through approved uCore
contracts. [Cronova MCP guide](https://github.com/zoyluoblue/cronova/blob/main/docs/AGENTS.md)

## Cline handoff

> Start in Plan mode from `uDOS.code-workspace`. Read workspace instructions,
> `DEV_ENGINEERING.md`, the uCore automation plan and the Depot contract.
> Confirm checkout and existing changes. Use this strategy as the acceptance
> brief for a Cronova qualification card. Cross-reference 2081d for packaging.
> Use a single reviewed milestone per Cline round. In Plan, record the selected
> model, wall-clock and spend ceiling and fixture resource budget. Use synthetic
> data, a disposable uFlow owner and isolated state. Present milestone evidence
> for review before installed-service changes or production cutover.

| Milestone | Acceptance evidence |
| --- | --- |
| 1. Depot and process smoke | Pin full commit and release assets. Verify manifest, digest, platform executable and offline reinstall. Start a disposable SQLite fixture. Prove one YAML dependency succeeds and that a failed prerequisite blocks its dependent. Record runtime footprint and service environment. |

Milestone 1 is **complete for macOS arm64**: 121 ms cold start, ordered dependency
held, failed prerequisite left its dependent `upstream_failed` and unrun, 28.7 MB
idle RSS, 156 KB database after two runs, no service installed. Findings that
constrain later milestones (in-process executor loses running tasks on restart,
console auth disabled by default, generated `cronova.key`, self-update and
sudo-elevating service commands) are recorded in the
[evidence record](../handovers/CRONOVA_MILESTONE1_2026-12-01.md).
| 2. uFlow timing and one Feed DAG | Reuse the current timing, admission and receipt contracts. Prove repeat delivery admits one run, stale revisions and revoked grants suppress dispatch, interrupted submissions reconcile, and invalid Feed input blocks downstream work. Prove unchanged content is suppressed and accepted content preserves provenance. |

Milestone 2 is **wired and partially proven** for macOS arm64. The timing wakeup DAG
loads, retries a failing delivery and logs each attempt with `try_number`, run id and
the fixed command; two triggers produced two runs, which is why admission idempotency
lives in uCore (`test_timing.py::test_admission_is_deterministic_and_idempotent`).
The Feed DAG is defined and validated but has deliberately not been fired at the live
Feed — that write belongs in the cutover window. Details, including the strict DAG
schema finding, are in the
[milestone 2 record](../handovers/CRONOVA_MILESTONE2_2026-12-01.md).
| 3. Recovery and integration | Test scheduler loss with executor alive, executor loss, uCore outage, reboot, sleep/wake, DST, missed windows, overlap, timeouts and cancellation. Measure detection and recovery. Compare against existing timing behavior. Test viewer MCP only if it reduces diagnostic work. |

Milestone 3 is **measured** for macOS arm64 against the pinned artifact: scheduler death
with a live executor is transparent (run finished `success`); executor death fails the task
explicitly with reason `executor lost` after a ~4/s probe loop; a 2.5-minute freeze drained
two missed minutes in four seconds and realigned; overlap queues, timeouts fire and
cancellation works. The consequence for uCore is that `executor lost` must be treated as an
uncertain outcome and a wake burst as normal. Real reboot, DST and pools remain open —
[evidence](../handovers/CRONOVA_MILESTONE3_2026-12-01.md). H5 then made both consequences
executable: the occurrence claim is exclusive under `BEGIN IMMEDIATE`, a claim older than
900 s is released and reconciled, an `interrupted`/`running` receipt marks the occurrence
`uncertain` (`executor-lost`) instead of completed, and the maintenance day key holds a
lost non-retry-safe job while allowing one retry for a retry-safe one. Measured 25 due
occurrences admitted 10/10/5 with zero duplicate claims across two wakers, where the
previous code produced five.
| 4. Cutover and retirement review | Demonstrate one active dispatcher and rollback without duplicate effects. Verify installation, removal and Depot receipts. Record timers, wrappers and dashboards that can be retired, their owners, measured savings and any remaining dependencies. |

**Milestone 4 begins with shadow mode, and the two surfaces need different treatment.**
`/api/host/schedules/tick` is idempotent per occurrence, so two callers cannot
double-admit: the timing wakeup needs a single owner flag, not a shadow period. The
maintenance jobs have side effects and no occurrence ledger, so that clock gets a
**seven-night shadow window** first: `POST /api/system/maintenance/shadow` projects
what a second dispatcher would have run, compares it with the in-process state and
appends a receipt, while running nothing. Cutover is gated on zero `owner-lagging`
and zero `owner-ahead` verdicts across the window.

**Retry policy at cutover:** a job interrupted by `executor lost` is retried
automatically when it is retry-safe, and every retry carries a per-day idempotency
key so a re-run cannot duplicate a completed effect. Duplicate management is the
cutover acceptance, not an optimisation.

Run uCore's timing, schedule administration and maintenance tests and the
existing MCP protocol tests when changing those contracts. Run
`python3 scripts/check_home_path_policy.py` from uCore before committing
path changes. Keep complete receipts for the base commit, binary hash,
commands, test results, correlation IDs and rollback outcome.
