# A02 / C05 handover — isolated app executor and lifecycle (22c21)

Date: 2026-12-11 · Scope: bounded first pass (plan S0–S7, checkpoints C1–C5)
on `main` in the primary checkout. No branch, no worktree, no push in this
round (per the uEngineering round instructions).

## What shipped

A server-owned, Docker-backed executor for **reviewed catalogue applications
only**, driven by a new optional `execution` block in the existing manifest —
no second catalogue, installer, scheduler, or queue. Snackbar is the client;
uCode is deferred. Core reading/uCode do not require Docker.

| Subtask | Files | Proof |
|---|---|---|
| S1 manifest contract | `backend/app/services/app_catalogue/manifest.py`, `installer.py` (wording) | `test_app_executor_manifest.py` — tag-only image, shell-string entrypoint, `rw` input, duplicate mounts, over-ceiling limits, block on skill/model/discovered all refused by field path; committed catalogue still validates |
| S2 argv builder + runner seam | `backend/app/services/app_catalogue/runner.py` | `test_app_executor_runner.py` — exact argv: `--network none`, `--memory/--memory-swap/--cpus/--pids-limit`, `--read-only`, `--tmpfs`, `--cap-drop ALL`, `no-new-privileges`, `readonly` mounts, env-file (never `-e`), no shell/socket/`--privileged` |
| S3 durable queue | `backend/app/services/app_catalogue/runs.py`, `backend/app/core/snackbar.py` (ctx registration) | `test_app_runs.py` — success receipt + output hashes; timeout/cancel/output-cap kills leave no container; log cap truncates with flag; missing credential fails pre-start and the secret value appears in **no** DB row/log/receipt; restart marks `running`→`failed`, queued resumes; mount escapes refused; `mission_id` preserved, never inferred |
| S4 API | `backend/app/api/app_runs_api.py`, `backend/app/api/routes.py` (beside catalogue registration) | `test_app_runs_api.py` — 202 + `run_id`, 403 non-admin, 404 unknown app/run, 409 not-ready/no-block/daemon-absent/image-absent/credential-missing; `audit_duplicate_routes.py` clean (456 routes, 0 duplicates) |
| S5 Unified Queue | `backend/app/services/unified_queue.py`, `backend/app/api/queue_api.py` | `test_unified_queue.py` — `kind="app-run"` bucket mapping, explicit-mission filter, failed-install `kind="app"` unchanged |
| S6 Snackbar client | `frontend-vue/src/surfaces/snackbar/panels/SnackbarAppsPanel.vue` (+ test) | 11 vitest passed; `vue-tsc` exit 0. Run only when `ready` + `execution` declared; verbatim refusal surfacing; `missionId` forwarded exactly like install. **No touch to `UCodeSurface.vue`.** |
| S7 docs + live proof | spec, guide, sprint doc, delivery-order amendment, this handover; `backend/tests/test_app_executor_docker.py` + `backend/tests/fixtures/app_executor/` | Live Docker run recorded below; `check_documentation_guides.py`, `check_app_catalogue.py`, `check_home_path_policy.py` exit 0 |

Checkpoints (local commits, not pushed): `5584c66` S1 · `9aa9741` S2/S3 ·
`024a9e1` S4/S5 · `6d43810` S6 · (S7 this commit).

## Contract summary

- `execution.kind: "container"` only. `image` pinned `name@sha256:<64hex>`;
  the executor **never pulls** — absent image is fail-closed `missing-runtime`
  (409). Image provisioning belongs to A03/A04.
- `entrypoint`: argv list, absolute argv[0]. `mounts`: named, unique; inputs
  `ro`, outputs `rw`; targets absolute without `.`/`..`. Nothing else mounted.
- Inputs are staged copies hashed into `<run>/input/<mount>`, mounted `ro`;
  outputs land in `<run>/output` only. A03 adopts outputs into a Binder.
- `network`: `none` (default) or `loopback` (host). Named-connector deferred.
- `credentials`: secret *names* only; values resolved audited
  (`actor=app-run:<id>`), passed via `0600` env file deleted after
  `docker create`, scrubbed from logs, never in DB/receipt.
- `limits`: `cpus`, `memory_bytes` (swap = memory), `pids`, `timeout_seconds`,
  `output_bytes`, `log_bytes`, each ceiling-bounded in code.
- Hardening always: `--read-only` + bounded `--tmpfs /tmp`, `--cap-drop ALL`,
  `no-new-privileges`, no `--privileged`, stdin closed, name
  `ucore-apprun-<run_id>`, labels for orphan reaping.
- Lifecycle: create → start → capped log stream → wait; kill TERM (grace,
  then KILL), always `rm -f`; atomic `receipt.json`.
- Recovery: labelled leftovers removed; `preparing`/`running`/`cancelling`
  → `failed` ("Interrupted by service restart"); `queued` resumes.
- Store: `$UDOS_HOME/runtime/apps/app-runs.db` + `runs/<id>/{input,output,logs.txt,receipt.json}`
  (removal = delete those visible paths). Preflight re-hashes the installed
  payload (`installer.verify`) before any start.
- Docker is already declared in `config/host-tools.json` (`docker` 29.10.1,
  `colima` 0.10.3, lane `oci-images`) — Q2 needs no config change.

Operator decisions adopted as the plan's recommended defaults (Q1–Q8):
digest-pinned image (never pulled), absent daemon ⇒ 409, staged-copy inputs,
single-flight depth 20, interrupted running ⇒ failed (explicit retry only,
cap 3), `none`+`loopback` only, `0600` env-file, live-Docker closure standard.

## Live Docker evidence (operator machine, 2026-12-11)

`backend/.venv/bin/python -m pytest -q backend/tests/test_app_executor_docker.py`
→ **3 passed** (Docker 29.10.1 via Colima, python:3.12-alpine base):

- `test_real_container_transform_…` — real output file `HELLO INPUT\n`;
  `token-present:True` in logs; secret value absent from logs; no labelled
  container left.
- `test_network_none_denies_loopback_probe` — exit 3, `probe: unreachable`.
- `test_cancel_removes_sleeping_container` — cancelled; no container left.

Two daemon-caught bugs were fixed in-round by this evidence: (1) `--mount`
read-only mounts need Docker's `readonly` field — a bare `ro` is rejected;
the builder now emits `readonly` and the unit test pins it. (2) Bind sources
must exist before `docker create`, and under Colima they must live in the
VM-shared `$HOME` tree (pytest `/private/var` tmpdirs are invisible to the
daemon) — the queue creates `input/<mount>` + `output` unconditionally, and
the Docker test sandbox sits under `$HOME` (production `UDOS_HOME` under
`~/Code` is visible).

## Deferred (out of this card)

A03 reading-pack payload/preview/Binder adoption/uninstall (`DELETE` stays
501) · A04 image/artifact pulling · `python-package`/`node-package` runtimes
and packaged skill-bundle execution (wording updated, behaviour unchanged) ·
named-connector/cloud networking · direct Vault/Binder mounts · scheduled/
unattended runs (hard-before claim stays `791b3` disposition) · uCode client ·
multi-run concurrency · image signing (digest-only until an Ed25519 trust
root, per D4) · log WebSocket streaming · run-dir retention/pruning policy ·
retiring the legacy fake `ContainerManager`/`/api/containers` (untouched).

## Checks

```
backend/.venv/bin/python scripts/check_backend_environment.py   # OK
pytest -q test_app_executor_manifest.py test_app_executor_runner.py test_app_runs.py
        test_app_runs_api.py test_app_executor_docker.py test_unified_queue.py
        test_roundtable_jobs.py test_app_catalogue.py test_app_installer.py
python3 scripts/check_app_catalogue.py scripts/audit_duplicate_routes.py
        scripts/check_home_path_policy.py scripts/check_documentation_guides.py
cd frontend-vue && npm run type-check && npx vitest run src/surfaces/snackbar/panels/SnackbarAppsPanel.test.ts
```

No catalogue entry declares `execution` yet — A03 brings the first runnable
reviewed app. Until then every entry correctly shows no Run button.
