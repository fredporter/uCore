# uDos Documentation

Updated 2026-12-04. Owner: uCore documentation; workflow contracts belong to uFlow, language learning to uCode, media provisioning to Sonic Screwdriver. This index consolidates guidance without copying source corpora or creating another runtime store. Maintain it with product changes; remove superseded entries after their replacements are verified.

## Work in uDos

Each flow below has one canonical guide. Follow the guide rather than an older page that
describes the same task.

- **Start a project.** Open Workflow → Mission Control and set an objective. Use Tasks to track the work and Queue to inspect background results. A Binder collects briefs, drafts and research. Select the Binder in the shared sidebar to rename it. Full guide: [Start a mission and keep a Binder](guides/MISSIONS_AND_BINDERS.md).
- **Find your files.** Open Settings → Apps → Vault to use the shared Vault sidebar. Use Knowledge for the installed Global Knowledge baseline and any Shared or Vault overlays. Keep personal edits in Vault or in a Shared collection you manage. Full guide: [Find knowledge and manage overlays](guides/KNOWLEDGE_AND_OVERLAYS.md).
- **Connect an account.** Choose Google or Apple in Settings → Feeds. Select the lists and sync direction in Connection settings. Use **Browse synced records** for an account's read-only snapshots. Legacy Snackbar collection links open the corresponding Vault view. Full guide: [Connect an account and sync](guides/CONNECT_ACCOUNTS_AND_SYNC.md).
- **Exchange files on Linux.** Use Apps to import or export bookmark HTML. Evolution and Thunderbird manage their own accounts. Check the workspace's adapter status before configuring sync. Full guide: [Exchange files on Linux](guides/FILES_ON_LINUX.md).
- **Prepare an edition.** Gather the selected material in a Binder and export locally. Review the audience, provenance and permissions before releasing it. uCore-Publish has an opt-in WordPress post transport for reviewed editions. Staging qualification and runtime integration remain open. Full guide: [Prepare and publish an edition](guides/EDITIONS_AND_PUBLISHING.md).
- **Install uCore.** On macOS, clone the repository and run `scripts/setup.sh` (the one supported beginner path); prerequisites and what the script writes are stated plainly, and the other installer scripts are labelled maintainer/unverified with their hazards. Full guide: [Install uCore on macOS](guides/INSTALL_MACOS.md).
- **Set up a fresh installation.** Start — or revisit from Settings → User Setup Story — at the beginner hub, which defines the shared status labels (Installed / Supported / Manual / Proposed / Unavailable) and links the sync steps to their single source. Full guide: [First-time setup and quickstart](guides/QUICKSTART.md).
- **Use local models, apps and skills.** Ollama is host-provided (uCore never installs a second copy); model downloads are durable jobs in the unified Queue; most catalogue apps are discovered-unqualified and never installable; removal answers 501. Full guide: [Offline models, apps and skills](guides/OFFLINE_MODELS_APPS_AND_SKILLS.md).
- **Recover a broken installation.** Symptom → read-only check → fix, without deleting data or secrets. Full guide: [Recovery](guides/RECOVERY.md).
- **Administrator setup (maintainer).** Creating the Google OAuth credentials a connection needs is an installation-administrator step, separate from beginner learning. Full guide: [Google OAuth app setup](guides/GOOGLE_OAUTH_SETUP.md).

## Role permission matrix (enforced — K09)

> **Enforced matrix.** K09 (`a46e5`, 2026-12-11) shipped this matrix as the
> single server authority in `backend/app/services/human_roles.py`: every
> surface resolves capabilities through it (`GET /api/identity/me` returns
> the `human_roles` block beside `publishing_capabilities`). The earlier
> K08 "target — not current grants" warning is retired because the grants
> below are now what the backend enforces; check the capability response
> for your own profile before relying on a row.

This matrix is enforced server-side. Google Workspace enforces direct Google access and local Drone task grants through backend checks; publishing, canon, applications, model management, execution scope and grant/revoke resolve through the same matrix. The `advancedView` display toggle is presentation only — it never grants authority (see `docs/handovers/K09_ENFORCE_ROLES_IDENTITY_2026-12-11.md`).

| Capability | Knight — regular user | Sorcerer — advanced user | Wizard — administrator |
| --- | --- | --- | --- |
| Missions, Binders, personal content, uCode, Sonic | Yes, owned/shared scopes | Yes, owned/shared scopes | Yes, administered scopes |
| Local Ollama | Yes | Yes | Yes |
| Direct external web/cloud access | No; request through an enrolled Drone | Yes, authorized providers | Yes, authorized providers |
| Cloud models, agents and APIs | No direct credentials or execution; scoped Drone service requests only | Yes, scoped and budgeted | Yes, including administration |
| Publish locally | Yes, owned materials | Yes | Yes |
| Publish to cloud | No; Drone cannot bypass this restriction | Yes, authorized destination | Yes, authorized destination |
| BitChat local messaging | Yes | Yes | Yes |
| Public uDos documentation and public Tombs | Read | Read | Read/curate |
| System administration, restricted system docs, open hood | No | No administrative grant | Full authorized access; software changes in external IDE |
| Read installed Global Knowledge | Yes | Yes | Yes |
| Curate canonical Global Knowledge/default datasets | Submit proposals only | Submit proposals only | Maintain/review canon and release editions |
| Grant/revoke human and device permissions | No | No | Yes |
| Manage domains, DNS, and publishing origins | No | No | Yes |

“Full access” still respects host ownership, provider credentials and release verification. Installed canon remains immutable to ordinary runtime writes; Wizard updates use reviewed editions. Personal and Shared overlays remain separate. Sorcerer is canonical; historical Sorceror is a migration alias. WordPress administrator status must never automatically grant local Wizard authority.

## Resource and network profiles

These profiles describe resources or enrolled device/service principals, independently of the owner's human role.

| Profile | Contract |
| --- | --- |
| Tomb | Public resource: selected published collection, provenance, license, digest/version and offline reader. Public means explicitly released, not everything in a Vault. |
| Crypt | Encrypted Tomb: protected payload with established encryption, separate key access and recovery. Public metadata must not expose private titles, messages or keys. |
| Drone | Network access: enrolled gateway with narrow request scopes, isolated provider credentials, cost/time limits, audit history and revocation. It never inherits its owner's Wizard role. |
| Beacon | Opt-in presence/resource advertisement for a Tomb, Crypt or Drone. Announces supported capabilities and addresses; discovery alone establishes neither trust nor permission. |

Knight may use local BitChat/LAN messaging without being granted direct external web/cloud access. External requests cross a Drone boundary which checks the requesting identity, allowed operation and destination. Responses retain provenance. Offline failure stays explicit; there is no silent cloud fallback. A Drone's own network authority cannot elevate a Knight's publication or administration permissions.


Google Workspace offers a local Drone gateway for read-only Google Tasks previews. A Wizard signs in to a Google connection they own, selects a task list configured for all records, and grants one local profile access for a chosen duration. The recipient opens **Drone task access** in Google Workspace to preview the shared list. Previews are limited to 100 tasks and one request per minute per grant. A Wizard can revoke a grant, and disconnecting Google revokes the connection’s grants. The gateway checks expiry, account, scope and revocation before provider requests. Credentials stay in the server secret store.

Local Drone access relies on host-trusted profile switching. Remote Drone enrollment and live provider qualification remain open.

K14 (card `2c647`, 2026-12-11) shipped a bounded first pass on disposable fixtures only: a `ucore-distribution-profile/1` descriptor contract (`backend/app/knowledge/profiles.py`) that refuses human-role strings as kinds, a Tomb adapter onto the shipped edition installer, an AES-256-GCM Crypt envelope (per-package data key, owner-recovery wrapping, no plaintext fallback, opaque public header), a read-only Drone descriptor projection, opt-in bounded Beacon `resources[]` refs, and settings-resolved Sonic consumption. Honest ceiling: integrity is digest-only (signing needs an operator-chosen trust root), lost Crypt recovery is unrecoverable, Drone is local Google-Tasks-only, Beacon discovery grants nothing, and the profile descriptors do not migrate stored human roles — K09 owns that separation. Handover: `docs/handovers/K14_DISTRIBUTION_PROFILES_2026-12-11.md`.

## BitChat and publishing flow

BitChat is a core messaging and networking surface. Current code supports LAN peer discovery/announcements and message WebSocket/polling flows. Beacon announcements are discovery, not proof of authenticated federation, BLE/LoRa delivery or encrypted messaging. Those transport/security guarantees need separate qualification.

uCore's `/bitchat` surface is its own same-server local chat: a SQLite store (`backend/app/services/bitchat_store.py`, `$UDOS_HOME/pods/bitchat.db`) plus WebSocket fan-out to browser clients of the one host (`backend/app/api/bitchat_api.py`). It is **not** the upstream `permissionlesstech/bitchat` app — that is a distinct BLE/Noise (optional Nostr) application with no Depot record, no verified build and no interop in this repository. The upstream leg stays a separate, deferred capability gated on Depot provenance (`6d717`) and Phase 4 (`b1ecd`); nothing is redistributed from here. Messages stay on this server: there is no BLE/LoRa/relay transport, no end-to-end encryption, and no offline outbox — a disconnected client queues nothing. Beacons are explicit-send only (the "Announce Beacon" button / `POST /api/network/mesh/announce`); mounting the surface or the WebSocket handshake never beacons (K14/K15 contract, pinned by test).

Messages can be deliberately saved into a Binder or converted into a task. A peer message or Beacon never executes a skill, joins a Mission or publishes content automatically. Mission is the objective; Binder is the resulting collection. Preserve sender, source and review state when promoting a message into work.

Publishing follows: select owned Binder materials → compile a versioned artifact → preview provenance, licenses and privacy → explicitly release to a permitted destination → optionally advertise a Beacon. Knight can release locally and use Ollama. Sorcerer and Wizard can release to cloud through a qualified provider adapter. Canon submissions enter Wizard review separately from public publishing. Crypt encryption/key delivery is separate from publishing public discovery metadata.

Current local export/preparation is not cloud deployment: retired docs-publish and generic Git/shell execution endpoints stay retired. Role-aware cloud publishing requires a qualified adapter, account/destination preview, backend permission checks and an auditable result. No new capability is granted by this documentation tab.

## Spatial and publishing URLs

| Internal authority | External destination | Mapping |
| --- | --- | --- |
| Accepted Binder edition and its local artifact | `https://udo.guide/` | Proposed path: `/editions/{slug}/{revision}` for a reviewed edition. The local artifact stays addressable by its Binder and edition IDs. |
| Graphical assets and generated layer derivatives | `https://cdn.udo.guide/` | Proposed path: `/layers/{layer-id}/{revision}/{asset}` for optimized derivatives. |
| Approved `udo.guide` editions and their published spatial metadata | `https://udo.place/` | Mirror `/editions/{slug}/{revision}` with the same edition ID, slug and revision. Provide `/grid/{location-id}` as a spatial view that links to those mirrored editions. |

Publish the same approved edition manifest to both domains. `udo.guide` supplies the canonical URL. `udo.place` serves the mirrored edition with that canonical URL in its page metadata and uses only approved GridCore fields in the spatial view. Coordinates and storage paths stay in their owning stores unless explicitly approved for publication.

The edition build resolves Vault links against its manifest. Use relative links between pages mirrored on both hosts, canonical `udo.guide` URLs for approved targets outside the mirror, and `cdn.udo.guide` URLs for approved graphics. Report unresolved or restricted links during preview. Apply corrections and withdrawals to both hosts using the same edition identity.

GridSmith converts coordinates locally through `POST /api/gridsmith/location/latlon-to-ucode` and `POST /api/gridsmith/location/ucode-to-latlon`. The publishing contract names the external destinations. Public path templates, DNS, TLS and hosting must be configured before those destinations can resolve a published resource.

Wizard manages the domain, route mapping and approved publishing origins. Sorcerer can cloud-publish a reviewed edition to an approved origin. Knight can publish local editions. The identity response (`GET /api/identity/me`) exposes `publishing_capabilities` and the full K09 `human_roles` block separately. The Binder publish endpoint enforces local access. Cloud delivery and DNS mutations require their own authorized integrations.

## Consolidation register

Keep one user-facing uDos Documentation entry beside the uCode learning tab. Public usage guides belong here; restricted system operations remain Wizard-authorized. uCode retains language curriculum. The scan below is a bounded record of what happened to each candidate — a candidate is not canon, and a product name is not evidence that its material should be archived or restored.

| Source | Canonical destination or owner | Recorded status |
| --- | --- | --- |
| uCore/docs/VAULT_BINDER_WORKFLOW_INTEGRATION.md | [Start a mission and keep a Binder](guides/MISSIONS_AND_BINDERS.md) | Redirected 2026-12-04; source keeps a banner and its content for provenance |
| uCore/docs/UKNOWLEDGE_OFFLINE_LIBRARY_ARCHITECTURE.md; docs/plans/KNOWLEDGE_READER_ALIGNMENT_2026-11-09.md | [Find knowledge and manage overlays](guides/KNOWLEDGE_AND_OVERLAYS.md) | Redirected 2026-12-04; both sources keep a banner |
| uCore/docs/UCORE_UCODE_ROLE_BOUNDARY.md | uCore architecture reference | Retained in place; it is a role/ownership reference, not a task guide |
| uCode/docs/learning-pathway/binders-and-publishing.md; specs/udo/udo-publish.md; specs/usxd/obf-publish.md | uCode and uCorePub | Owned by another repository; edition work is summarised in [Prepare and publish an edition](guides/EDITIONS_AND_PUBLISHING.md) |
| SonicScrewdriver/docs/REVIVAL-PLAN-2026-09.md | Sonic Screwdriver | Owned by Sonic; its current brief overrides older Tomb-as-public-or-encrypted wording |
| ARCHIVED/DevStudio-2026-06-21/docs/specs/mission-control-proseui.md; docs/plans/mission-control-dev-plan.md | [Start a mission and keep a Binder](guides/MISSIONS_AND_BINDERS.md) | Recovered as objective, queue and Binder concepts; old paths and coupling excluded |
| ARCHIVED/DevStudio-2026-06-21/docs/specs/WEB3_CONVERGENCE_BRIEF.md | none | Excluded: historical aspirational transports and crypto claims |
| ARCHIVED/uConnect-2026-06-21/docs/GHOST_MODE.md; docs/course/lesson-1-markdown-grimoire.md | none | Excluded: fake identity and obsolete role grants discarded |
| ARCHIVED/DevStudio-2026-06-21/docs/NARRATOR.md | none | Excluded from the guide set; terminology only, narrative substitution is not encryption |
| ARCHIVED/DevStudio-2026-06-21/docs/specs/UDN-SONIC-V2-001.md; docs/UDN-ECOSYSTEM-001.md | none | Excluded: historical evidence, not a current contract |
| uCore/backend/app/identity/wordpress_rbac.py; services/mesh_transport.py; api/bitchat_api.py; services/docs_publish.py | none | Retained as implementation evidence, not a user tutorial |

Consolidation order: inventory and mark authority/date → reconcile against this matrix → author task-focused guides → preserve provenance and redirect superseded pages → verify links, offline reading and capability enforcement. Do not bulk import archived docs into the canonical baseline, and do not archive or revive a document because of the product name attached to it. K09 covers roles/migration, K14 network/resource profiles, K15 BitChat, and F10 Mission attribution; these remain backlog work.
