<!-- path-policy: allow-literals -->
# Ecosystem Storage Architecture

**Status:** Canonical
**Updated:** 2026-11-30

## Ownership boundary

| Location | Owner | Lifecycle |
| --- | --- | --- |
| `~/Code/<repo>` | Git repositories | Clone, develop, archive independently |
| `~/Code/.udos` | uDOS runtime | Detachable and destructible as one unit |
| `~/Code/Depot` | SonicScrewdriver | Retained delivery artifacts only; hash-verified, self-cleaning, receipt per removal |
| `~/Vault` | Sovereign user | One private Git-backed User Vault |
| `~/Shared/<vault>` | Workspace owners | Zero or more independent Shared Git repositories |
| `~/Public/<vault>` | Publishers or Wizard | Zero or more independent Public Git repositories |
| Standard credential paths | User and owning applications | Survive uDOS removal |

`UDOS_HOME` defaults to `~/Code/.udos`. It owns application configuration,
logs, indexes, caches, model data, container data, generated state, runtime
metadata, compatibility archives and shared toolchains.

Credentials and operating-system integration are deliberately excluded:
`~/.ssh`, `~/.gitconfig`, `~/.config/gh`, `~/.npmrc`, `~/.docker`, `~/.kube`,
`~/.codex`, macOS Keychain and application-owned `~/Library` data.

## Depot boundary

`~/Code/Depot` is the retention boundary for delivery artifacts. It is visible
on purpose, and it is owned by SonicScrewdriver, not by uDOS runtime state.

- Retained: pinned installers, capsule payloads, and pinned dependency bundles
  that a consumer installs from offline. Each file is registered in
  `depot_manifest.json` with its SHA-256 and byte size.
- Not retained: model weights and OCI layers (their owning stores under
  `UDOS_HOME/runtimes`), user documents (`~/Vault`, `~/Shared`, `~/Public`), or
  upstream clones. Provenance lives in the distribution catalogue, not in a
  clone tree.
- Curation: `sonic depot register|verify|gc --depot ~/Code/Depot`. Serving
  requires an explicit artifact root, binds loopback by default, and answers
  only for files registered in the manifest; unregistered files, directories
  and paths outside the root are not reachable.
- Removal is never silent. Every retention or removal action writes a JSON
  receipt under `Depot/receipts/`, and retention may never drop the only
  verified copy of an artifact a consumer still pins.
- The distributable base catalogue is Layer 0 data in
  `~/Public/global-knowledge/datasets/distribution_catalogue.json`, authored in
  the `global-knowledge` repository. The local instance (retention state,
  verification results, receipts) stays in the Depot and is never committed.

## Vault Git and remote contract

### Repository visibility and authority

| Boundary | Repository and owner | Access and content |
| --- | --- | --- |
| Personal Vault | One repository at `~/Vault`, owned by the sovereign user. Any archive remote is user-owned and private. | Personal notes, Binders, drafts, source captures, and Layer 2 overlays. Use the public [User Vault seed plate](../plates/vault/user_vault_seed.yaml) to initialise an independent private repository. |
| Shared vaults | One repository per workspace at `~/Shared/<vault>`, owned by the workspace owners. | Read and write access follows explicit repository membership and grants. Keep collaborative material and Layer 1 overlays here. Use the public [Shared Workspace seed plate](../plates/vault/shared_workspace_seed.yaml) to initialise each workspace with its own history and access rules. |
| Public vaults | Independent public repositories at `~/Public/<vault>`, owned by their maintainers. | Public reading and scoped maintainer writes. A public vault can expose an approved collection or an open collaboration source. Public directory listing and repository access are separate decisions. |
| Published repositories | Publisher-owned distribution repositories or sites, with a local copy under Public where applicable. | Serve approved editions or selected exports. Record the edition, source commit, destination, and publication receipt. A Public vault may serve as the publishing source when the publisher explicitly selects it. |
| Global knowledge | One Wizard-maintained canonical repository, authored in the Code checkout and installed at `~/Public/global-knowledge`. | Public Layer 0 reference material. The user runtime reads it as immutable. The Wizard reviews proposed changes and owns the canonical seed data, standards, Sonic device catalogue, and distribution catalogue. |

Public seed templates carry reviewed starter content and a template version.
Instantiation copies that content into the destination repository and records
its template identity. Each instance owns its subsequent files, commits, and
access grants. Template updates can be previewed and applied additively. Repair
fills missing starter files while preserving user edits. Restore uses the
instance's own history or verified recovery receipt.

Use [Vault seed template notes](plans/VAULT_SEED_TEMPLATE_NOTES.md) to develop
the proposed contents in Notepad Markdown, link evidence to decisions, and
track approved changes through Git.

Moving material between boundaries requires an explicit selection and
destination grant. Share selected material with a Shared workspace or publish
an accepted edition through its approved destination. Keep restricted history,
raw sources, and local paths inside the source boundary unless individually
approved for release. Check outgoing Markdown links and citations against
the recipient's access before publication and preserve provenance in the
private receipt. Contributions to global knowledge enter Wizard review as
proposed changes. Layer 1 and Layer 2 overlays resolve locally in their
respective vaults.

Product and learning documentation lives in the owning source repositories.
uCore indexes the documentation roots in uCore, uCode and uCodePlus and
displays them in the separate **Documentation** library. Its index is
rebuildable from those repositories.

Onboarding requires one free Gmail account and one free GitHub account. Use a
user-owned private GitHub remote for the personal archive index and authorized
Git history. GitHub is required to complete archiving and publishing. A local
checkpoint or export can be staged offline. Publishing distributes an explicitly
approved edition from the authorized GitHub destination and records the
published commit. The destination grant controls writes and the destination
repository's visibility controls who can read the result.

Keep active Git checkouts local. On Mac, offer visible iCloud Drive storage
using the signed-in Apple Account, including iCloud+ when available. Google
Drive is another archive payload destination. Store sealed, losslessly
compressed payloads with hashes and restore locators in the Git-backed index.
GitHub Actions can validate the index and run authorized publication or upload
jobs. uFlow owns grants, scheduling, checkpoints and recovery receipts. Verify
the remote Git checkpoint and restore the exact payload from its destination
before making it eligible for authorized local offload.

See the [vault preservation and sync spec](plans/VAULT_PRESERVATION_AND_SYNC_SPRINT_2026-11-29.md)
for implementation and acceptance details.

## Private document layout

Active Binders are top-level folders identified by their Binder records.
`Sandbox/` holds drafts and captures without a Binder. `Memory/` groups
durable documents and exported artifacts by purpose. Host activity, dispatch
feeds, intake originals, knowledge overlays, and publishing exports use
their Memory collection paths. Move files with their owning service so
future writes use the same location. Dispatch records and contribution bundles
use `Memory/Activity/Transport/`. Retired Binder folders use
`Memory/Archive/Archived Binders/`. Task and Mission state remains in the
workflow runtime under `UDOS_HOME`.

See the [User Vault layout](plans/USER_VAULT_LAYOUT.md) for the collection map
and migration record.

Use the [document history and provenance contract](plans/USER_VAULT_LAYOUT.md#document-history-and-provenance)
for Binder and Notepad saves, research and planning citations, and index
consumers.

## Compatibility links

The current workstation temporarily retains zero-storage links at historical
paths while active code is migrated. They are compatibility interfaces, not
approved write targets. New code must resolve `UDOS_HOME` instead.

## Drift prevention

Three controls apply:

1. The workspace `AGENTS.md` gives every compatible coding agent the same
   storage, ownership and lifecycle contract.
2. `scripts/check_home_path_policy.py` rejects newly added hard-coded uDOS
   state paths in staged changes or supplied CI diffs.
3. CI applies the checker to additions in pull requests and pushes. Historical
   references are migration debt, not precedent for new work.

Literal legacy paths in migration documentation require the explicit
`path-policy: allow-literals` marker. Individual exceptional lines require a
`path-policy: allow` comment so exceptions remain searchable.

## Destruction contract

Destroying or snapping off uDOS may include `~/Code/.udos` and selected code
repositories only. It must never remove document vaults, credentials, Codex
configuration or general application data without a separately approved plan.
