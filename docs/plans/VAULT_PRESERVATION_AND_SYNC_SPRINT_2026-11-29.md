# Vault preservation and platform sync sprint

Status: proposed for Cline implementation. The Inbox prototypes demonstrate fixture behaviour. Live connectors and production integration require acceptance.

## Contract

- uCore hosts the surfaces and catalogue. uFlow owns grants, schedules, runs, receipts and source action approval. Reuse Gate A/B for timing, pause, replay and restart. Platform adapters do not create another scheduler.
- Use Git for authoritative history. The User Vault is one repository. Each Shared and Public vault has its own repository, and global knowledge is one Wizard-maintained Layer 0 repository. Preserve stable account-scoped source IDs, SHA-256 of original bytes and provider provenance. Keep UUIDv7 revision IDs for existing preservation records and map them to Git commits. Stage objects and manifests before advancing heads. Duplicate replays reuse receipts and payloads. A revert creates a new Git commit referencing the restored content. Surface divergent histories for review.
- Isolate compressed history from the working Binder and rebuildable caches. Deduplicate inside the authorized Vault boundary. Select a lossless codec only where it saves bytes. Preserve exact original restore and measure bytes added, reused, peak staging, overhead, recovery copies and actual source reclamation independently. Consider chunking only on demonstrated gains. Keep user data in the settings-resolved Vault and rebuildable runtime state under UDOS_HOME.
- SPOOL exports a verified complete history or an incremental package with explicit base requirements. UNFURL previews dependencies and diffs, verifies manifests and payloads, and restores into a separate destination before advancing any head. Reject missing bases, tampering and unsafe paths. Test restore with the primary Vault and source unavailable.
- Feed is the rebuildable search/catalogue view. A Nugget is a compact extract with an exact source citation. Binder editions pin source, recipe and output versions and reference the accepted Git commit. Publication receipts record the distributed edition, Git commit and destination.
- Legacy spool_archive can record only an excerpt or binary placeholder before unlinking a source. First gate: make source removal fail closed unless an exact-byte preservation and independently verified recovery receipt covers that precise item. Feed activity receipts cannot authorize removal. Contacts are never deleted. Source cleanup and purge remain separately governed.

Product documentation and learning content are indexed from the uCore,
uCode and uCodePlus repositories into the separate Documentation library.
Global knowledge holds the canonical seed data and Sonic device catalogue.

## Account, archive and publishing acceptance

- Require one free Gmail account and one free GitHub account for onboarding.
  Require an authorized GitHub destination to complete archiving or publishing.
  Private archive history and its index use a user-owned private remote.
- Use the Mac's signed-in iCloud Drive, including iCloud+ where available, or
  Google Drive for sealed archive payloads. Keep the live checkout local.
  Record the commit, paths, sizes, hashes and restore locators in the index.
- Use GitHub Actions for index validation and for uploads or publication when
  the destination grants support them. Use the Mac adapter for iCloud Drive.
  Keep recovery data in durable storage and use transient Actions artifacts for
  check outputs. Publish only an accepted edition through the approved GitHub
  destination.
- Verify the pushed Git checkpoint and read back the remote archive against its
  manifest before authorizing local offload. On macOS use native download
  eviction for eligible iCloud files. Prove restore into a fresh checkout,
  including exact bytes, offline retry, a concurrent edit and quota failure.
  Release dependent uFlow tasks when the required output and checks are recorded.

## Platform surfaces

Each surface shows source scope, Sync or Sync & Archive, run now, schedule, pause/resume, receipts, archive history, byte accounting, search and restore. Sync reconciles records and supported writes by stable IDs. Sync & Archive also commits preservation history. Scheduled sync does not imply cleanup.

| Owner | Initial sources and constraints |
| --- | --- |
| uCoreMac | Apple Mail full message and attachments, Notes exports and separate assets, Contacts explicit merge, Reminders update in place, Safari bookmarks and Reading List, hydrated iCloud folder trees. Rich or incomplete Notes remain on hold. |
| uCoreLinux | Local recursive folders and Firefox/Zen bookmark exports first. Expose capability gaps explicitly. |
| uCoreGoo | Drive trees including Google-native exports, Gmail, Contacts and Tasks through scoped adapters. Google/Android surface stages share captures until acknowledged and retries offline with stable IDs. Confirm native platform capabilities before exposing them. |

## Delivery and acceptance

The [document history and provenance contract](USER_VAULT_LAYOUT.md#document-history-and-provenance)
carries the AV-02 reference model into Binder and Notepad saves, research
and planning notes, and authorised tool updates.

1. **AV-01 · Vault history, SPOOL and UNFURL.** Fail closed on legacy cleanup first. Test exact dedup, selective compression, changed revision, revert, divergence, safe complete/incremental restore, missing bases, corruption and crash recovery. Show byte accounting and restore from independent media.
2. **AV-02 · Binder, Feed and Nuggets.** Rebuild catalogue and historical editions from archives. Use Baby Shark fixtures to reproduce ticket counts, matched spend windows, eCPA and the 75% plan. Verify that an older citation survives a revision and publishing only exposes the approved edition.
3. **AV-03 · Mac, Linux and Google/Android surfaces.** Implement the common connector contract in the owning repos. Cover stable IDs, duplicate retries, missing and conflicting updates, archive fidelity, review-only source release and explicit unsupported actions. Use fixture tests first and disposable accounts for live acceptance.
4. **AV-04 · Ongoing governed sync.** Reuse Gate A/B schedules and authorization. Test restart, sleep, overlaps, stale schedules, revoked grants and offline replay. Lock the source cleanup path behind current verified recovery and explicit authorization. Demonstrate both modes and rollback by pausing policies and restoring prior references.

First Cline round: AV-01 only, in Plan mode, four active hours. Review base SHA, local changes and applicable repo instructions. Use fixture-only state. Run focused tests and repository checks, including the uCore path policy check when paths change. Record exact commands, results, changed paths and the next verified step. No deployment, live cleanup or publication in this sprint setup.

Prototype reference: the Inbox folder named uCore archive prototype contains file and folder capture, Mail and Notes export search/restore, Contacts merge, Reminders fixture reconciliation, Safari review and platform-scoped run-due examples. These are references for the existing ecosystem, not a second production Vault or scheduler.

## System health and resource budget

Use one uCore health snapshot for platform surfaces and uFlow admission. Keep host metrics separate from Vault preservation status and provider quotas. Resolve capacity on the actual target and staging volumes. Track available bytes, configured free-space reserve, Vault quota, projected peak working bytes, write queue, and recovery-copy and fixity status. Use existing host telemetry for memory pressure, CPU/load, battery/power and network constraints where available. Expose freshness, scope and unsupported metrics. An aggregate Ready / Constrained / Blocked status must identify the binding constraint.

Before starting and at checkpoints, budget unique stored bytes after deduplication and measured compression, metadata, temporary staging, index growth, transfer and restore or compaction workspace. Count bytes still in Trash or retained by snapshots as occupied until the filesystem reports reclaim. Keep primary, recovery and provider storage figures distinct. Unknown or stale capacity blocks space-consuming writes and destructive actions until refreshed; low-space read-only catalogue and search remain usable within their limits. Report physically added, reused and reclaimed bytes after every run.

Set operator-configurable headroom, concurrency and staging limits per Vault and host. Prefer streaming, batch size reduction, deduplication and selective lossless compression before adding storage. Evict rebuildable caches first. Defer nonurgent or intensive work under resource pressure and resume from checkpoints with backoff. Compaction, restore and recovery have their own admission checks. Pruning cannot remove pinned history, unverified originals or required recovery copies to meet a quota.

Acceptance: simulate low disk, unmounted volumes, stale metrics, concurrent reservations, oversized staging, memory/power pressure and restart during writes. Show that reservations prevent races, the health panel explains each hold, and a paused job resumes once resources recover without duplicate output or provenance loss. Record safety margins and measured fallback behaviour on Mac and Linux first; distinguish Android and provider-reported limits from local host capacity.


## Autonomous operation and System notifications

Both Sync and Sync & Archive should run unattended across supported connectors after a reviewed uFlow policy grants the specific source, schedule, budget and effects. Reconcile after restart, retry transient failures with bounded backoff, and resume from durable checkpoints when constraints clear. Preserve pause and revocation. Conflicts, exhausted retries, incomplete captures and destructive source actions retain their existing review and verification gates.

Emit durable state changes from uFlow into the existing System surface. Show failed or blocked workflows, degraded connectors, low storage and stale recovery evidence. Record reason, impact, last attempt, retry timing and owner. Deduplicate notifications by profile, workflow and failure episode, update them as recovery progresses, and mark them resolved when recovery is verified. Acknowledge and resolve are distinct. Keep sensitive payloads out of notification text.

Notifications deep-link to the exact run, connector or Vault health view, with retry, resume or configuration controls where authorized. Use allowlisted internal destinations, preserve profile authorization, and fall back to the System page when a target has expired. Do not force navigation during a background run. Verify permission isolation, missing targets, repeated failures, restart persistence, recovery resolution and the end-to-end route from actionable notification to corrected run.
