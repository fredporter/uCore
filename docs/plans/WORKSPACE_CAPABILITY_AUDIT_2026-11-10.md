# Workspace capability audit — 2026-11-10

N03 source inventory. Owner: uCore connections subsystem; UI: Apps workspaces. This records implemented code, not live account/platform certification. No provider calls were made.

## Operation matrix

<!-- capabilities:begin -->

Recorded from `backend/app/services/connections/capabilities.py`. Do not edit by hand:
`python3 scripts/check_connection_capability_matrix.py --check` fails when this block
and the declared adapter contract disagree (`--write` regenerates it).

| Provider | Mode | Adapter | Platforms | Requires | Account identity |
| --- | --- | --- | --- | --- | --- |
| Google | direct-cloud | GoogleAdapter | Darwin, Linux, Windows | `connection_and_permissions` | `oauth_profile_email_and_subject` — health.account records the profile email; the stored credentials keep the OpenID subject (sub) and it is re-checked at every token use |
| Apple | local-apps | AppleAdapter | Darwin | `macos_automation_permission` | `host_local_account_not_recorded` — the adapter is scoped to the apps on this Mac and stores no account identity |

| Provider | Collection | Native identity | Discover | Read | Create | Update | Delete | macOS | Linux | Writable fields | Recorded limitation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Google | tasks | TaskList.id + '/' + Task.id | yes | yes | yes | yes | no | read-write | read-write | title, body, status, due | Native field round-trip qualification pending. |
| Google | contacts | People API resourceName (people/<id>) | yes | yes | yes | yes | no | read-write | read-write | title, body, emails, phones, starred | A new contact joins the selected group; people/me means no group change. An update sends the remote etag and is rejected when the contact changed. Starred is the Google starred contact group; native field round-trip qualification pending. |
| Google | notes | none: no adapter path | no | no | no | no | no | unsupported | unsupported | none | No Drive notes adapter exists. Use Snackbar file handoff for Drive notes. |
| Google | calendar | CalendarListEntry.id + '/' + Event.id | yes | yes | yes | yes | no | read-write | read-write | title, body, start, end | Start and end are required for create and update. An update sends the remote etag and is rejected when the event changed. Native field round-trip qualification pending. |
| Google | mail | Gmail message id (users/me/messages/<id>) | yes | yes | no | yes | no | read-write | read-write | read, starred, flags | Update needs an existing linked message; a new message is never created. Colour flags map through labels configured for this connection. Existing message flags and read state only: no sending and no copying. Read is capped at 200 messages per label. |
| Apple | tasks | Reminders list id + '/' + reminder id | yes | yes | yes | yes | no | read-write | unavailable | title, body, status, due | A missing mapped reminder is reported, never recreated or deleted. Native field round-trip qualification pending. |
| Apple | contacts | Contacts person id | yes | yes | yes | yes | no | read-write | unavailable | title, body, emails, phones | A new contact needs an explicit Contacts group; 'all' is rejected. Existing addresses are preserved; only absent values are appended. VIP membership is a scoped group outside the writable fields. |
| Apple | notes | Notes folder id + '/' + note id | yes | yes | yes | yes | no | read-write | unavailable | title, body | Only plain notes can be updated; attachments or rich HTML are rejected. Rich Apple Notes stay read-only here: edit the original to preserve formatting and attachments. |
| Apple | calendar | calendarIdentifier + '/' + event uid | yes | yes | yes | yes | no | read-write | unavailable | title, body, start, end | Start and end are required for create and update. An update is rejected when the event stamp changed. Native field round-trip qualification pending. |
| Apple | mail | RFC Message-ID header of the message (not mailbox-unique) | yes | yes | no | yes | no | read-write | unavailable | read, flags | Update needs an existing linked message; a new message is never created. At most one colour flag; more than one is rejected before any write. Inbox only, first 200 messages. Existing messages only: no sending or copying. Message-ID is not guaranteed unique across mailboxes, so two messages can produce the same replica key. |

Account selection: `explicit`. No account is selected automatically. Browsing needs an explicit ?account= connection id and an unknown id is rejected; the combined view attaches the provider, account label and connection id to every record; push targets only the replicas of this connection or an explicit data.destinations entry; Google sign-in asks for prompt=select_account with one-use profile-bound state.

Caveat: health.account is a display label, not a uniqueness constraint: two Google connections can record the same email address.

<!-- capabilities:end -->

Both adapters implement discovery, pull and restricted push paths. `representation` explicitly selects writable fields; this is not evidence of lossless native round trips. Recurrence, attachments, rich formatting and provider permission metadata require separate fixtures and qualification before promising preservation. No remote deletion capability is established by this audit. Browser bookmarks/reading lists use manual HTML exchange, separate from these native adapters.

Linux has no registered live provider: CollectionStore accepts only apple/google and SyncEngine registers those two. Apple availability requires Darwin and native app automation permission. Google availability metadata means the adapter exists, not that credentials, consent, role authorization or network access are ready. Linux may use qualified Google direct-cloud access; Evolution/Thunderbird native adapters remain unavailable.

## Identity and authority

Replica identity is `connection + "kind:" + remoteId` (`backend/app/services/connections/engine.py:131,138`). The native identity per collection is recorded in the matrix above; it is not a display name. Google Tasks and Calendar qualify the native id with the task list or calendar id, Apple Calendar with `calendarIdentifier`, and Apple Mail uses the RFC `Message-ID` header, which is **not mailbox-unique**: two messages can produce the same replica key on `store.replicas(connection, remote)` (`store.py`), so that collision risk is recorded rather than implied. Fixing it changes existing replica keys and belongs with recovery qualification, not with this inventory.

Account identity is asymmetric and the prose used to be silent about it. A Google connection records `health.account` (the profile email) and keeps the OpenID subject as `account_subject` (`google_auth.py:222,227`), re-checked whenever a Drone token is used (`google_auth.py:248-250`). An Apple connection records **no** account identity at all: the adapter is scoped to the apps on this Mac.

No account is selected automatically. `connections_api.records` needs an explicit `?account=` connection id and answers 404 for an unknown one before filtering (`connections_api.py:503-524`); the combined view attaches `provider`, `account` and `connection` to every record (`connections_api.py:537-547`); the engine pushes only to replicas of this connection or an explicit `data.destinations` entry (`engine.py:191-200`); Google sign-in asks for `prompt=select_account consent` with one-use profile-bound state (`google_auth.py:167`). The honest caveat: `health.account` is a display label, not a uniqueness constraint — two Google connections can record the same email address and nothing prevents it.

`connections_api.profile` selects the authenticated active profile rather than a caller-supplied profile and restricts mutation origins to localhost. CollectionStore scopes connection lookup by profile. Display names alone are not identity. Shared combined records can have multiple replicas, so the combined collection must not be presented as a native account browser.

Current reviewed API gate authenticates the profile and checks mutation origin. It does not itself implement Wizard/Sorcerer/Knight or scoped Drone authorization. Trace all entry points, scheduler and OAuth callbacks before claiming role enforcement. Presentation preferences cannot authorize effects. Existing OS/provider consent remains necessary.

## Execution and lifecycle

SyncEngine uses a profile lock and bounded worker; cancellation waits for the worker because native calls cannot safely be killed. Failure/backoff and acknowledgement paths exist. These details do not establish safe retry after every partial remote mutation; qualify interrupted creates and conflict handling. Store permits pull/both directions, selected lists/records and explicit flag rules. Account mapping changes and cross-provider propagation require reviewed previews; avoid silently widening scope.

Reuse existing connection store, sync engine and uFlow execution contracts. No new store, daemon or scheduler is authorized by this inventory. Existing ownership must be traced for removal, credentials and retained replicas before claiming safe uninstall/disconnect.

## Next qualification

1. Delivered: the per-operation contract is recorded in `capabilities.py`, rendered as the matrix above and checked for drift. Still open: field-loss fixtures and round-trip evidence per writable field.
2. Test two accounts with colliding native IDs, profile changes and replica provenance; do not silently choose an account for ambiguous links.
3. Audit role/Drone enforcement across manual sync, automatic sync, discovery, preview and OAuth.
4. Unsupported and read-only states now render from the contract in the Connections panel; enabling native collection editing still needs field-loss fixtures.
5. Qualify create/update acknowledgement, interrupted export, disconnect and recovery with disposable adapters before live account round trips.

Evidence: backend/app/api/connections_api.py; backend/app/services/connections/{store,engine,providers,apple,google_auth,capabilities}.py; scripts/check_connection_capability_matrix.py. Existing tests: test_connection_providers.py, test_connection_collection.py, test_connections_api.py. This source plan has the existing sprint document lifecycle and no runtime storage impact.
