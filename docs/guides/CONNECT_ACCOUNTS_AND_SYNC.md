# Connect an account and sync

A connection is a named account plus the collections you selected from it. It starts disabled,
with a small selection, and it stays local: selected records are copied into your own collection
with a link back to their source.

## Before you start

For Google, create the credentials first — see [Google OAuth app setup](GOOGLE_OAUTH_SETUP.md).
Apple access depends on host permission for the apps you select.

## Connect

1. Settings → Feeds → expand **Add a feed**, then choose **Connect** (Apple on this Mac), **Add Workspace** (Google Workspace) or **Add Gmail**.
2. Choose the collection types **before** signing in. Adding types afterwards can require
   signing in again so the new scopes are granted.
3. For Google, finish sign-in in your system browser and return. For Apple, choose lists and
   folders when prompted.
4. Select one small test list or group, then **Pull into local collection**. Use a named
   list/group as the sync boundary; individual-record selection narrows it further.
5. Save, run **Sync now**, then inspect health and the imported records.
6. Check titles, completion state, dates and source links. Review possible duplicates and
   conflicting edits before combining anything.

## Verify a round trip

1. Switch only that collection to **Push and pull** and save.
2. Edit one disposable test record locally, sync, and confirm the change in the original app.
3. Change it in the original app, then confirm the next pull.
4. Sync once more and confirm no duplicate appeared.

Do not test with an important contact, event or note. Choosing both Apple and Google does not
copy records between accounts; cross-account sharing needs an explicit destination.

## K04 pilot scope and limits (2026-12-10)

The selected-scope proof for the Mac pilot covers **one Reminders list** (push and pull) and
**one Contacts group** (pull only), exercised against fakes of the native apps
(`backend/tests/test_k04_snackbar_sync_proof.py`). The live disposable-Mac round trip is
still an operator-assisted step; until that evidence is recorded, every provider keeps
`qualified: False` and the capability matrix keeps its "qualification pending" limitation
text. Known limits the pilot must record when run: due-date fidelity on Reminders, and
Contacts phones/emails append-only behaviour (existing addresses are preserved; only absent
values are added). Mail is excluded from the pilot: its Message-ID is not mailbox-unique
across mailboxes.

Cadence, stated plainly in Snackbar: Apple connections can run **scheduled local intake**
on this Mac; Google connections run **manual only** and are treated as an explicit
Advanced direct-cloud option. iCloud and account sign-in stay with macOS and the native
apps — uCore never takes over that authentication.

## Bookmarks and reading lists are a manual exchange, not a connection (K06 / C09)

Bookmarks, favourites and reading lists are **not** a connection collection: they cannot be
selected as a sync scope, and no provider adapter reads them. The current working boundary
is manual HTML file exchange in Vault (Bookmarks and reading lists): export bookmark HTML
from Safari, Chrome, Firefox or Edge and import it here, or export `udos-bookmarks.html`
here for manual import into a browser. uCore never reads or mutates live browser databases,
and your browser owns continuous cloud sync. Caps and known losses, stated plainly: ≤2 MB
and ≤5,000 links per file; http/https links only (credential-embedded URLs rejected,
unusable anchors counted as skipped in the import result); folder nesting flattens to the
Bookmarks / Favorites / Reading List buckets on export; `ADD_DATE` and icon attributes are
dropped; a link once favourited stays favourited on a plain re-import; locally edited
titles are preserved on re-import while unedited titles follow the new export. Reading-list
items carry a local "Read locally" flag in Vault and are not projected into the activity
feed (bookmarks are). Continuous browser integration remains a separately qualified
adapter; nothing in this card qualifies it.

## Collections

Google supports tasks, contacts, calendar and mail. Apple supports tasks, contacts, notes,
calendar and mail. **Google notes are not supported** — there is no adapter path for them, so a
selection that includes notes will not produce records. Preflight reports this instead of
attempting a partial write.

Connected records are read-only snapshots until a collection is marked writable. **Browse synced
records** shows an account's snapshots; legacy Snackbar collection links open the corresponding
Vault view.

## If it looks broken

Start at [Recovery](RECOVERY.md) (connection health row), then return here.
Disconnected connections keep their local records. A `qualified: False` ceiling
above is the expected state today, not a fault to reinstall over.

## Where the contract lives

- Provider and collection capability matrix: `backend/app/services/connections/capabilities.py`,
  checked by `scripts/check_connection_capability_matrix.py`.
- First-run walkthrough: [First-time setup and quickstart](QUICKSTART.md).
