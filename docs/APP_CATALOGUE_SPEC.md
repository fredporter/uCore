# Application Catalogue Specification

## Overview

uCore offers an application for installation from one file: `config/app-catalogue.json`.
An entry records who owns the application, where its bytes come from, what licence they
carry, which platform the build runs on and which host tools must already be present.
Nothing else in uCore may offer an install.

The contract has three owners, and they do not overlap:

- `backend/app/services/app_catalogue/manifest.py` validates the file.
- `backend/app/services/app_catalogue/resolver.py` reports what this host has.
- `backend/app/services/app_catalogue/installer.py` is the only writer of an installed
  payload.
- `backend/app/services/app_catalogue/runner.py` builds the container argv and
  `backend/app/services/app_catalogue/runs.py` owns durable run jobs (A02/C05).

`backend/app/core/artifact_store.py` holds the primitives they share — hashing, atomic
JSON, destination refusal and the retain/restore pair used by rollback.

## The catalogue file

```json
{
  "schema": "ucore-app-catalogue/1",
  "schema_version": 1,
  "reviewed": "2026-12-10",
  "owner": "uCore Engineering",
  "entries": [
    {
      "id": "ollama",
      "name": "Ollama",
      "type": "application",
      "owner": "uCore Engineering",
      "review_status": "reviewed",
      "reviewed_at": "2026-12-10",
      "licence": "MIT",
      "provenance": {
        "source": "https://github.com/ollama/ollama/releases",
        "attribution": "Ollama is distributed under the MIT licence."
      },
      "release": {
        "source": "host-tool",
        "host_tool": "ollama",
        "version": "0.40.19",
        "signature": null
      },
      "platform": { "os": ["macos"], "cpu": ["arm64"] },
      "requirements": { "host_tools": ["ollama"], "runtime": "native-binary", "disk_bytes": 0 },
      "conflicts_with": ["host-tool:ollama"]
    }
  ]
}
```

`type` is one of `application`, `model` or `skill`. `review_status` is `reviewed` or
`discovered-unqualified`; a discovered row exists so its owner is visible, and it is never
installable. A `reviewed` row needs `reviewed_at` and a licence on the allow-list (MIT,
Apache-2.0, BSD-3-Clause, ISC, CC0-1.0, public-domain). The allow-list is a code constant
so widening it is a visible decision.

`release.source` is `host-tool` or `depot`. A `host-tool` release names the tool
(`host_tool`) or the owner-managed checkout (`host_path`) its bytes come from and carries
no digest, because uCore does not stage it. A `depot` release names `artifact`, and
requires `sha256` (64 hex) and `bytes`, because uCore does stage it.

`requirements.host_tools` lists tools by the names `config/host-tools.json` declares.
`runtime` is `native-binary`, `python-package`, `node-package` or `undeclared`; only
`native-binary` is installed in this card, and `undeclared` is reserved for discovered
rows. `conflicts_with` holds `host-tool:<name>` entries or other catalogue ids, and an
entry may not conflict with itself.

## Skill entries (A06)

A `type: skill` entry publishes a reviewed skill through the existing skills
registry — it is not a second installer path. Publication and execution stay
separate (decision D1): builtin skills publish as host-provided with nothing
staged, and externally packaged Python/shell bundles may be catalogued but are
never installed or executed in-host until the A02 executor lands.

A skill entry carries a `skill` block, valid only on that type:

```json
{
  "skill": {
    "skill_id": "summarise_excerpt",
    "requires": {
      "extensions": ["ucore-skills"],
      "apps": [],
      "capabilities": ["knowledge.search"]
    },
    "uninstall_effects": "Disabling hides this builtin skill from the run paths; …"
  }
}
```

- `skill_id` names the registry skill. The gate
  (`scripts/check_app_catalogue.py`) refuses an unknown id and any drift in
  release `version` or `uninstall_effects` against the registry projection
  (`backend/app/skills/catalogue.json` v2 is the reviewed roll-up: version,
  provenance, licence, review status/date, `optional`, `requires`).
- `requires` uses the D6 vocabulary: extension ids, catalogue app ids and
  `capability_requirements.json` keys. Host programs stay in
  `requirements.host_tools`. Unresolvable capabilities or undiscovered
  extensions block with `kind: dependency`; `requires.apps` existence is
  cross-entry and is enforced by the gate.
- The resolver reports a registry-present skill as `provided-by-host` (even
  while the operator has it disabled — disable is a run-path gate, not an
  absence), puts it in `detection.skill`, and never marks it `installable`.
  `installer.install` refuses every skill entry with an A02 reason before a
  byte is written.
- Enable/disable is installation-wide state (`$UDOS_HOME/skill-state.json`,
  key `_skills_enabled`), default enabled, gated by `manage_applications`.
  Core (non-optional) skills refuse disable with `409`; the manifest's
  `uninstall_effects` text is shown verbatim. Packaged-skill removal stays
  A03/C06: `DELETE` keeps its `501`.
- AI-produced uCode stays draft-only: the manifest reserves
  `output_kind: draft` with `validation: not-run` (A05's labelling). No
  validator is invented here, and Vault/workflow bridges stay unregistered.

## Execution contract (A02/C05)

A reviewed `type: application` entry may declare an optional `execution` block --
the only contract under which the server-owned executor runs it. Validation is
structural and fail-closed (``manifest._validate_execution_block``); the executor
owns lifecycle and never invents authority the block did not declare:

```json
{
  "execution": {
    "kind": "container",
    "image": "example.test/demo@sha256:<64 hex>",
    "entrypoint": ["/usr/bin/demo", "--run"],
    "mounts": [
      {"name": "input", "kind": "input", "target": "/data/in", "access": "ro"},
      {"name": "output", "kind": "output", "target": "/data/out", "access": "rw"}
    ],
    "network": "none",
    "credentials": ["DEMO_TOKEN"],
    "limits": {"cpus": 1, "memory_bytes": 536870912, "timeout_seconds": 120}
  }
}
```

- `kind: container` is the only first-pass kind. `image` must be pinned
  `name@sha256:<64hex>`; tag-only/`latest` is refused. The executor **never
  pulls** -- the image must already be present locally (`docker image inspect`),
  else `missing-runtime` (409 at the API). Image provisioning is A03/A04's.
- `entrypoint` is an argv list (never a shell string); argv[0] must be absolute.
- `mounts` are named and unique; inputs are always `ro`, outputs `rw`; targets
  are absolute in-container paths without `.`/`..`. Nothing else is mounted --
  no HOME, no repository, no canon, no secrets dir, no Docker socket.
- `network` is `none` (default, `--network none`) or `loopback` (host network;
  e.g. a local Ollama). Named-connector/cloud modes are deferred (K09).
- `credentials` are secret *names* only. Values resolve at run start from
  `SecretStore` (audited, actor `app-run:<id>`), pass via a `0600` env file
  deleted after `docker create`, and are scrubbed from captured logs. They are
  never written to the job DB, receipt, or logs. Missing credential fails
  before any process starts.
- `limits` (`cpus`, `memory_bytes` with swap = memory, `pids`,
  `timeout_seconds`, `output_bytes`, `log_bytes`) carry in-code ceilings
  (`EXECUTION_LIMIT_CEILINGS`); over-ceiling, zero, or unknown keys are refused
  by field path. Undeclared limits take bounded defaults, never "unlimited".
- The block is valid only on a reviewed `type: application` entry. A block on a
  `skill`/`model` entry or a `discovered-unqualified` row is refused: packaged
  skill-bundle execution stays refused; the executor runs applications only.

**Lifecycle and hardening (always):** `--read-only` rootfs with bounded
`--tmpfs /tmp`, `--cap-drop ALL`, `--security-opt no-new-privileges`, no
`--privileged`, stdin closed, deterministic name `ucore-apprun-<run_id>`, labels
`ucore.app-run=1` / `.id` / `.app` for orphan reaping. `docker create -> start ->
stream logs to capped file -> docker wait`; cancel/timeout/output-cap breach:
`docker kill` TERM (grace, then KILL), always `docker rm -f`. Terminal state
writes an atomic `receipt.json` (exit code, output manifest with hashes/sizes,
limits snapshot, secret *names* only).

**Inputs/outputs:** caller-named files (validated inside Vault/Shared/run
staging; repo/canon/secrets/HOME and symlinks refused) are staged as hashed
copies under `<run>/input/<mount>` and mounted `ro`; outputs land in
`<run>/output` only. A03 owns adopting outputs into a Binder. Read-only mounts
use Docker's `readonly` mount field (a bare `ro` is rejected by the daemon --
live-proven in S7).

**Durable jobs:** SQLite `$UDOS_HOME/runtime/apps/app-runs.db` (removal = delete
that visible file), single-flight, depth cap 20, attempts cap 3 for *explicit*
retries only, `auto_retry` always false. State vocabulary:
`queued -> preparing -> running -> completed|failed|cancelled|timed_out`
(`cancelling` transient). On startup, leftover labelled containers are removed
and their `preparing`/`running`/`cancelling` jobs marked `failed`
(interrupted by service restart) -- a mutating run is never silently re-run;
`queued` jobs resume. API (all mutations `manage_applications`-gated):
`POST /api/catalogue/{id}/runs` (202), `GET .../runs`,
`GET .../runs/{run_id}`, `GET .../runs/{run_id}/logs?tail=`,
`POST .../cancel`, `POST .../retry`. The Unified Queue projects
`kind="app-run"` (see its ``normalize_app_run``).

Docker is declared in `config/host-tools.json` (`docker` 29.10.1, `colima`
0.10.3, lane `oci-images`). An absent daemon refuses runs with 409; core
reading and uCode do not require Docker. The legacy fake
`ContainerManager`/`/api/containers` are **not** reused and remain
unreformed -- retiring them is a separate card.

## Integrity policy

Integrity is fail-closed. `release.signature: null` records a digest-only release and is
accepted. A *declared* signature is refused until a trust root is configured, because an
unverifiable declaration is a claim, not a control. A digest is verified twice: once
against the source artifact before anything is written, and again on the staged copy.

## States

The resolver reports one state per entry on this host:

- `provided-by-host` — the host already owns it (Ollama). Never installable.
- `missing-runtime` — a required host tool, or the owner-managed checkout, is absent.
- `unavailable` — the platform, a conflict or the disk says no.
- `available` — reviewed, resolvable and not yet installed; installable.
- `updating` — a different version is active; installable.
- `ready` — the active version matches and its bytes verify.
- `unverified` — the active payload no longer matches its install manifest.
- `failed` — the last attempt failed and nothing is active.
- `downloading`, `verifying` — the step an install is currently in.

Every blocking reason is reported with a `kind` (`platform`, `runtime`, `conflict`,
`disk`) and a detail an operator can act on. `installable` is `true` only for a `depot`
release with no blocking reason in an `available` or `updating` state.

## Where state lives

Installed state is mutable ecosystem state and belongs under `UDOS_HOME`:

    UDOS_HOME/apps/<id>/active.json          which version is live and what it replaced
    UDOS_HOME/apps/<id>/payload/<version>/   the verified artifact and its install manifest
    UDOS_HOME/apps/<id>/previous/<version>/  the retained copy a rollback restores
    UDOS_HOME/apps/<id>/last-attempt.json    the failing step of the most recent attempt
    UDOS_HOME/apps/staging/<id>/             scratch; never a source of truth

The catalogue file itself is committed and read-only at runtime. Nothing is written into
the checkout, the Vault, the Shared Vault or Layer 0 canon; a destination inside any of
them is refused.

## Installer steps

An install reports a receipt, in order: `admit`, `download`, `verify`, `manifest`,
`reverify`, `install`, `retain`, `activate`, `release`.

`admit` asks storage admission for the space on the real volume. `download` materialises
the artifact from the Depot into staging while hashing. `verify` compares that digest and
size with the catalogue. `manifest` writes `install-manifest.json`. `reverify` re-hashes
the staged bytes from disk. `install` copies them into `payload/<version>/`. `retain`
keeps the previously active version. `activate` replaces `active.json` atomically, with
state `ready`, or `updating` when a version was already active. `release` returns the
storage reservation.

Any failure writes `last-attempt.json` with the failing step, leaves `active.json`
untouched and raises. A rollback verifies the retained bytes before the pointer moves and
keeps both payload trees, so a second rollback returns.

## Refusals

- A host-provided application: "provided by the host; installing a second copy beside
  'ollama' is not offered."
- A runtime that would need a second managed environment: `python-package` and
  `node-package` are refused rather than installed into a new environment.
- A conflict with a present host tool.
- A digest that does not match, before any write.
- A destination inside the repository, the Vault or canon.
- `DELETE /api/catalogue/{id}` answers `501` with a reason: data-preserving removal is
  A03/C06's acceptance, not this card's.
- `POST /api/extensions/{id}/install` and `/repair` refuse in the body (`success: false`,
  HTTP 200 so an older client keeps its route) and spawn no `git`, `pip`, `npm` or `rm`.

## Non-goals

There is no second package store, scheduler, downloader or environment manager here. This
card reads the Depot or a host tool; durable downloads are A04, the reading-pack payload
is A03/C06, uninstall with data preservation is A03/C06, and model or skill entries arrive
with their owners. (Execution landed as A02/C05 above: a server-owned container executor
under the reviewed `execution` block -- no second scheduler, no image pulling, no host
shell fallback.)

## Evidence

```bash
python3 scripts/check_app_catalogue.py
backend/.venv/bin/python -m pytest -q backend/tests/test_app_catalogue.py
backend/.venv/bin/python -m pytest -q backend/tests/test_app_installer.py
backend/.venv/bin/python -m pytest -q backend/tests/test_installer_fail_closed.py
backend/.venv/bin/python -m pytest -q backend/tests/test_app_executor_manifest.py backend/tests/test_app_executor_runner.py backend/tests/test_app_runs.py backend/tests/test_app_runs_api.py backend/tests/test_unified_queue.py
backend/.venv/bin/python -m pytest -q backend/tests/test_app_executor_docker.py  # skipif no daemon
cd frontend-vue && npm run type-check
cd frontend-vue && npx vitest run src/surfaces/snackbar/panels/SnackbarAppsPanel.test.ts
```

