# Cronova milestone 2 — timing wakeup and one Feed DAG

1 December 2026 · uCore Engineering · macOS arm64 · Cronova v0.5.0 (`cronova-v0.5.0-darwin-arm64`)

Milestone 2 of [the Cronova supervision plan](../plans/CRONOVA_RUNTIME_SUPERVISION.md):
one uFlow timing wakeup and one Feed pipeline under Cronova, with uFlow keeping
admission, grants, run ids and receipts.

## What uCore now owns

| Artifact | Role |
| --- | --- |
| `backend/app/services/cronova_dags.py` | Emits the two DAGs and refuses any that could grant themselves authority |
| `backend/app/services/cronova_probe.py` | Read-only liveness, pin and drift probe; the service-registry stanza |
| `config/service-registry.example.yaml` | The `cronova` entry (loopback, `/readyz`, no restart adapter) |
| `backend/tests/test_cronova_dags.py` | 13 tests on DAG authority and Cronova's strict schema |
| `backend/tests/test_cronova_probe.py` | 17 tests on loopback refusal, status mapping and pin drift |

The timing DAG is one task and carries **no schedule data**: it POSTs to
`/api/host/schedules/tick`, and uCore reloads the current registration and derives
due occurrences itself, so a stale DAG revision cannot reintroduce an old schedule.
The Feed DAG submits one **fixed staged file** to `/api/feed/ingest` with
`--data-binary @path`; fetch, validation and normalisation stay with the producer,
and the endpoint decides whether the content is new.

## Evidence from the live run

Fixture: disposable SQLite, ephemeral loopback port, a stub of the tick endpoint that
returns 500 on odd calls and 200 on even ones so the retry policy is exercised.

| Check | Result |
| --- | --- |
| DAG loads | 5 DAGs, no parse error |
| First trigger | calls 1 (500) then 2 (200) — `try_number: 2`, `max_retries: 2`, `state: success` |
| Attempt log | `wake/2` shows the fixed `curl` command, the response body and `exited with code 0` |
| Second trigger | calls 3 (500) then 4 (200) — a **second run**, also success |
| Authority | every delivery is a plain POST to a uCore entry point; the DAG holds no grant, no run id and no receipt |

Two triggers produced **two runs**, each retried once. That is the correct division of
labour: Cronova guarantees *delivery*, and admission is idempotent on the uCore side —
`backend/tests/test_timing.py::test_admission_is_deterministic_and_idempotent` proves
the endpoint converges on one run for repeated, reordered and restarted deliveries.

## Finding that would have bitten at cutover

**Cronova parses DAG files strictly.** A `schema: ucore.cronova.dags/1` key made the
whole file fail to load with `field schema not found in type parser.dagYAML`, and the
only trace was one ERROR log line — `cronova dags` simply did not list it and the
trigger returned `404 dag not found`. `as_yaml()` now drops uCore-only metadata and
emits only `CRONOVA_DAG_FIELDS` / `CRONOVA_TASK_FIELDS`; a test pins that.

## Not yet exercised

The Feed DAG is defined, validated and rendered, but it has not been fired at the live
Feed: doing so writes an observation into the running user's feed. That run belongs in
the cutover window with a synthetic source and a disposable owner, together with
revoked-grant suppression and interrupted-submission reconciliation on the live
endpoint. Milestone 3 (scheduler loss with executor alive, executor loss, reboot,
sleep/wake, DST, overlap, timeouts, cancellation) and Linux amd64 remain open.
