# Connect an account and sync

A connection is a named account plus the collections you selected from it. It starts disabled,
with a small selection, and it stays local: selected records are copied into your own collection
with a link back to their source.

## Before you start

For Google, create the credentials first — see [Google OAuth app setup](GOOGLE_OAUTH_SETUP.md).
Apple access depends on host permission for the apps you select.

## Connect

1. Settings → Connections → **Add Google account** or **Add Apple account**.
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

## Collections

Google supports tasks, contacts, calendar and mail. Apple supports tasks, contacts, notes,
calendar and mail. **Google notes are not supported** — there is no adapter path for them, so a
selection that includes notes will not produce records. Preflight reports this instead of
attempting a partial write.

Connected records are read-only snapshots until a collection is marked writable. **Browse synced
records** shows an account's snapshots; legacy Snackbar collection links open the corresponding
Vault view.

## Where the contract lives

- Provider and collection capability matrix: `backend/app/services/connections/capabilities.py`,
  checked by `scripts/check_connection_capability_matrix.py`.
- First-run walkthrough: [First-time setup and quickstart](QUICKSTART.md).
