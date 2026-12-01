# Universal compatibility and Mac file monitoring

30 November 2026 · Perth

uCore runs locally on macOS and Linux. Snackbar admits intake, Vault owns
recoverable source history, and uFlow owns reviewed actions and Binder work.
An observation records a change to a local file. It does not establish which
app or person made it, or whether a provider has finished syncing.

## Compatibility matrix

| Check | Mac | Linux | Pass evidence |
|---|---|---|---|
| Runtime and profile | Native Apple Silicon runtime and approved Mac app permissions | uCoreLinux on Cinnamon Full and Xfce Light | Cold start, restart, profiles, offline shell, denied permissions |
| File intake | Locally available iCloud folders, Finder Documents, Pages exports, exported text or notes | Configured Drive sync folder, Firefox HTML, Thunderbird EML | Source path/identity, byte-exact Vault restore, Feed or Binder link |
| Office | Pages, Numbers and Keynote source retained, Markdown/Marp derivatives | Google web editor links, local exports and Markdown/Marp | Compare format fidelity, offline behavior and no implicit transfer |
| Personal data | Native Contacts, Reminders, Calendar and Mail | Explicit Google Apps connector, Firefox and Thunderbird exports | Structured contact cards, Lists and Feeds, dedup, profile isolation |
| Runtime distribution | Native Mac packages through Depot | x86-64 Mint Cinnamon/Xfce, Sonic and pinned dependencies | Signed upstream provenance, matching digest, offline staging, rollback, boot on qualified hardware |
| Teletext | Sonic P100 and P600–609 | Same reader and catalogue | Missing or corrupt Depot artifact appears unverified; keyboard and return navigation work |

Entry points are uCore, uCoreMac, uCoreLinux, uCoreGoo, SonicScrewdriver, and
uCode/GridCore. Apple Silicon stays on native macOS. Windows is outside the
support matrix. Record fixtures, real host tests, failing checks and blockers
separately, with repo revisions, host versions and reproduction commands.

## First workflow examples

1. **Process Documents into Binders.** Select the actual Documents folder
   through a profile-scoped grant, including iCloud Desktop & Documents where
   enabled. Preview recursive inventory, aliases, package directories,
   excluded or unsupported types, placeholders, and duplicate candidates.
   Offer a batch mapping to existing or new Binders, then intake approved
   files by bounded batches. Originals go to Vault history. Binder records pin
   the source commit and link Markdown/Marp derivatives or the original where
   conversion is unavailable. Reruns reconcile moves and revisions without
   cloning Binders. Preserve the original folder structure and provide a
   per-file outcome, failed-item retry, and restart checkpoint.
2. **Collate and archive.** Use a dedicated iCloud working folder, a Pages
   export folder and a folder of text notes as separate sources. An app-private
   database, including Apple Notes, uses the native connector or exports.
   Preview bytes and eligible sources, commit exact originals, and independently
   restore and verify each item. Emit receipts for the user to inspect. Keep
   archive history and Binder links through path changes. Surface stale
   snapshots, write conflicts and paused jobs in System.
3. **Install or update external tooling.** Select a release and target
   architecture, verify provenance, SHA-256 and size against the catalogue,
   stage through the visible Depot, then use the owning installer or Sonic
   route after review. Prove cold-cache offline installation, version and
   health checks, duplicate-safe retries, rollback and receipt retention.
   Separate an update plan from Depot retention and from user-file cleanup.

## Mac monitor and space recovery

The first implementation scans selected local roots every minute while the
existing macOS uCore addon runs. It uses directory metadata, detects appearances,
changes, unique same-folder moves, disappearances and allocation changes between
successful scans. It reports allocated bytes and volume free space, and exposes
the largest observed local files for review. It does not read file payloads or
perform cloud transfers. Atomic bounded state is under the existing uCore data
directory. Large, inaccessible or incomplete scans show an unavailable state and
preserve the previous baseline. Polling can miss transient edits and does not
attribute actions to other apps or establish provider sync state.

The preservation sprint should wire this view into Snackbar and Vault, reuse
AV-01 exact-byte preservation and verified restore, and separate a reviewed
archive action from a reviewed space-recovery action. Record actual before and
after free space and report shared/APFS allocation as estimates. Confirm current
path, content revision, provider availability and restore evidence before each
action. For iCloud working folders use the macOS **Remove Download** path where
appropriate and verify cloud presence and offline restore expectations
independently. File deletion can propagate to other devices and is a separate
decision. Future automation needs explicit Gate A/B grants, resource admission,
bounded retry and recovery verification. Qualify against disposable fixtures
before enabling live folders. This round authorizes neither live cleanup nor
automatic provisioning. See [Apple’s iCloud Drive guide](https://support.apple.com/en-gb/guide/mac-help/-mchl1a02d711/mac).

## Future Mac Photos/iPhoto intake and uCodePlus processing

uCoreMac owns permissioned intake. Qualify Apple Photos and legacy iPhoto
exports separately. Preserve the exported original and available metadata,
edits and component relationships for Live Photos, RAW+JPEG and bursts.
Avoid direct writes to the app’s library database. Use a reviewed cleanup
preview with duplicate evidence and a verified restore path before any
source-side storage action. Apple Photos and iCloud retain ownership of sync.

The Vault keeps byte-exact originals and local catalogue records with stable
source IDs, checksums, rights, provenance and links to each derivative.
uCodePlus owns optional description, tagging, cataloguing and derivation.
Track edited descriptions, lossless and lossy compression separately, and
retain parameters and quality results. Store vectorisation and Teletext block
art as separately versioned derivatives. Offer offline NFT-ready metadata and
artwork packaging as an optional export. Require an explicit publishing
decision for any external transfer, wallet use or minting. Use disposable
photosets to prove round-trip restoration, deduplication, derivative lineage
and profile isolation before live qualification.

### Future Web3 routing

Route all blockchain interactions through Zen Browser, including chain
selection, wallet connection, signing, minting and transaction approval.
uCodePlus prepares the offline export package and opens an explicit Zen
handoff after review. The browser wallet owns credentials and consent.
If Zen or the required wallet capability is unavailable, show the work
as blocked. Return public transaction references to the local catalogue
only after user approval.

## Cline launch brief · card b229c

Start in Plan mode and present the evidence plan for review before Act. Read
the workspace instructions, then record each repository’s base SHA, working
tree status and the upstream status of AV-02, AV-03 and AV-04. The monitor
and this document are in the shared working checkouts. A fresh worktree
from main may omit them. Read the shared diff as evidence and propose a
reviewed baseline or isolated patch before testing it. Classify an absent
baseline or host as blocked and continue independent checks.

Run checks in this order:

1. Inventory entry points and owners across uCore, uCoreMac, uCoreLinux,
   uCoreGoo, SonicScrewdriver, and uCode/GridCore. Confirm that tests and
   claims refer to the same source revisions. Use a disposable UDOS_HOME,
   synthetic source files and a disposable Depot.
2. Exercise Documents-to-Binders with a nested tree, duplicate and renamed
   files, an unsupported format, an unavailable root, a simulated placeholder
   and an interrupted intake. Verify per-file outcomes, pinned Binder source
   revisions, idempotent retry and byte-exact restore from the Vault.
3. Check the monitor on Mac for stable baselines, incomplete scans, profile
   isolation, allocation accounting and restart recovery. Measure synthetic
   archive and staging bytes. Treat space-recovery approval and Finder
   eviction as a separate gate. Use Linux fixtures for Drive folder handoff,
   Firefox bookmarks and Thunderbird mail, then record any missing host proof.
4. Exercise Depot/Sonic on disposable staging. Test signed provenance, a
   corrupted payload, architecture mismatch, offline dependency completeness,
   update rollback and Teletext P600–609. Capture both the read-only
   qualification result and the outstanding physical Mint boot gate.
5. Submit a matrix of pass, fail and blocked results for each platform and
   workflow, with revisions, commands, receipt IDs, byte totals, rollback and
   the next acceptance gap. Route archive implementation gaps to the owning
   AV card. Keep Photos/iPhoto, uCodePlus derivatives and Zen Browser Web3
   routing as future contract work.

Run this round with fixtures. Live iCloud/Google data, account cleanup,
tool installation on the host, boot media writes, publishing, wallet actions,
and deployment need their own reviewed scope.

## Development automation and API budget

Advance coordinates engineering acceptance and successor eligibility from
verified commits, evidence and receipts. Cline Kanban owns development
cards, dependencies and worktrees. Cline executes the reviewed round.
uFlow owns durable user workflows, approvals, Vault/Binder work and retries.
Keep one authority for each run. Roundtable is an optional independent review
pass for material disagreement or a high-risk decision. Record each reviewer
and the resolved finding on the owning card. Qualify this chain using the
existing tools before considering a third-party MCP orchestrator.

Use an available, approved provider that passes the same Plan, tool-use and
verification checks. Included allocations, named free models and
`openrouter/free` are eligible. Record the effective provider and model
on the run receipt. Treat quota, balance and rate-limit errors as bounded
recovery events. Resume from the last accepted checkpoint and prevent a second
launch of the same successor. Keep paid fallback off until the operator
sets a per-round and daily USD cap. No automatic top-ups.

Use the existing uCore BudgetManager for requests it controls. Confirm
whether external Cline CLI calls bypass it. For a paid external route, use a
dedicated Engineering key with a provider-enforced credit limit where
available, reserve budget before concurrent launches and reconcile actual
usage against provider records. Keep development and user-workflow keys and
usage distinct. Keep secrets out of cards, prompts and receipts.

First prove one local chain at zero incremental spend. Record provider/model,
attempts, tokens or requests, billed usage, review settlement and the next
card's worktree and launch count. Test a simulated exhausted allowance and
a permitted fallback, then verify that a denied paid attempt remains
resumable. Use the same evidence gate for every provider.

### Automatic progression in Cline and uFlow

Use the same acceptance behavior in both lanes. Once the current unit has
verified completion evidence and its review or approval requirements are met,
record the result and start each newly eligible successor once. A failed or
paused unit stays visible and resumable. After restart, reconcile existing
runs before starting work. Keep downstream work blocked until its prerequisites
are complete. An already granted policy can carry the chain forward while
fresh approvals pause it at the relevant step.

For Cline, prove that Kanban plus Advance can settle one completed card and
start the next eligible card in its own worktree without a manual button
press. For uFlow, prove that a verified Vault intake can trigger an approved
Binder follow-up, with a durable run ID and receipt for each step. Reuse the
existing scheduler and approval records for each lane. Exercise duplicate
completion messages, restart between completion and launch, revoked grants,
and a provider or storage failure in fixtures. Verify exactly one successor
run and a useful explanation when progression is blocked.

## Universal file and record index

Maintain a profile-scoped local index across filesystem paths, synced-folder
observations and permissioned proprietary app records. Connectors report the
source ID, revision, availability, observed time, permissions and supported
actions. Keep provider state distinct from local availability, Vault
preservation and Binder links. An inaccessible source remains unknown.
Mark a source missing only after a complete authorized observation.

A canonical record groups linked source records and revisions. Preserve each
source ID, locator and history. Use verified content hashes to identify
byte-identical payloads, connector IDs to follow moves and revisions, and
type-specific evidence to propose cross-provider matches. An equal name,
timestamp or normalized field is insufficient for automatic consolidation.
Keep versions, conversions, derivatives and different app records distinct
even when they share bytes. Deduplicate storage where exact bytes match.

Build an enriched local view by combining complementary fields with provenance.
Record the adapter or user that supplied each value. Preserve competing
values, show disagreements for review, and keep user decisions through
re-indexing. Support reversible link, merge and split operations. A local
merge never authorizes source deletion or provider writeback. Explicit
writeback uses connector permissions, revision checks and receipts.

Qualify repeated imports, renamed files, cross-provider exact matches,
same-name different content, overlapping metadata, concurrent edits, offline
or partial scans, revocation, profile isolation, reversible merges and stable
Vault/Binder links. Report candidate matches, confirmed matches, conflicts,
limitations and verified storage savings separately.
