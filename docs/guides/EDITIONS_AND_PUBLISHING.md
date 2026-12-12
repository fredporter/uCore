# Prepare and publish an edition

An edition is a versioned artifact compiled from material you own. Preparing one is local work;
releasing it to a destination is a separate, explicit step with its own permissions.

## Prepare

1. Gather the selected material into a Binder. Do not assemble an edition from loose files.
2. Export locally and review the audience, provenance and permissions before releasing anything.
3. Preview the unresolved and restricted links the build reports. A broken reference is a
   decision point, not a warning to ignore.
4. Check the licenses and privacy of everything included. Publishing public discovery metadata
   is separate from encrypting a payload.

## Release

1. Choose the destination. Local release is available to every role; cloud release needs an
   authorized destination and a qualified provider adapter.
2. Preview the account and destination before releasing.
3. Release, then read the result. A release that cannot complete must report failure; there is no
   silent fallback to another transport.
4. Optionally advertise a Beacon. A Beacon announces that a resource exists; it never grants
   trust or permission.

## What is not publishing

Local export and preparation are not cloud deployment. The retired docs-publish endpoints and
generic Git/shell execution endpoints stay retired. Role-aware cloud publishing requires the
adapter, the preview, backend permission checks and an auditable result — all four.

## What is actually shipped (honest ceiling)

Aligned with the K07 record (`docs/handovers/K07_REPOSITORY_PUBLISHING_ALIGNMENT_2026-12-11.md`);
nothing below claims more than it states:

- **Fixture compile only.** The in-repo Binder/Tomb compile path is
  fixture-scoped and Wizard/owner-gated (`POST /api/publish/binder`). It
  proves compilation, not deployment.
- **Edition install contract shipped; K5 record partial.** Stage/verify/
  activate/rollback for knowledge editions is shipped code with tests. A
  disposable-Public rehearsal record exists
  (`docs/plans/KNOWLEDGE_K5_RELEASE_RECORD_2026-12-11.md`: source revisions,
  package digest, staging results, tested rollback, browser offline-read
  walkthrough; backend three-layer overlay precedence pinned and disposable
  browser Binder intake exercised in the S5 lanes) — but the K1–K5
  production gate stays open: feed re-import is still owed by `98110`
  (uCorePub codec absent), a three-layer *browser* overlay walkthrough is
  not claimed, and the reader consuming `active.json` is not implemented.
- **Runtime docs deploy: Unavailable (410).** The retired docs-publish
  endpoints stay retired; there is no in-app deployment path.
- **No branch protection.** uCore `main` currently has no branch-protection
  rule or ruleset (K07 GitHub API inventory: 404 / `[]`). “Protected release”
  is an operator decision, not a shipped gate — nothing here may claim it.
- **Distribution profiles: fixture proof only (K14, `2c647`).** A Tomb
  descriptor now maps a validated edition onto the shipped installer
  above, and a Crypt envelope seals fixture files with AES-256-GCM
  (owner-recovery wrapping, opaque public header, no plaintext fallback).
  This proves the descriptor/envelope contract on disposable roots — it
  is not a protected release, not signed (digest-only until an operator
  chooses a trust root), and not a live Vault/Public deployment. See
  `docs/handovers/K14_DISTRIBUTION_PROFILES_2026-12-11.md`.

## Where the contract lives

- Edition compiler and publisher implementation: `uCorePub` (extension `ucore-publish`).
- Knowledge-edition install contract: `backend/app/knowledge/editions.py` +
  `backend/app/api/knowledge_editions_api.py`.
- Spatial destinations and URL mapping: [uDos documentation](../UDOS_DOCUMENTATION.md).
- Who owns which document: [Documentation ownership](../DOCUMENTATION_OWNERSHIP.md).
