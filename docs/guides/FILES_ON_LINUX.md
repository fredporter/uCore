# Exchange files on Linux

uCore on Linux hosts the workspace; it does not take ownership of other applications' accounts
or data. Bookmarks are the file type uCore itself imports and exports.

## Bookmarks

1. Open **Apps**.
2. Choose import or export for bookmark HTML.
3. Import writes into the collection you select; export writes a standard bookmark HTML file at
   the destination you choose.
4. Verify the imported titles and folders before trusting a large export. A browser-specific
   folder layout may be flattened on import.

## Mail and calendar accounts

Evolution and Thunderbird keep managing their own accounts. uCore does not become the mail
store, and it does not import a client's account database.

## Sync

Check the workspace's adapter status before configuring sync. The Linux platform addon is an
optional extension, gated to `platform: linux`; when it is not loaded, host notifications and
desktop integration are unavailable and the surface reports that rather than degrading silently.

- Platform addon status: see the [extension register](../EXTENSION_REGISTER.md) (`ucore-linux`).
- Environment repair: [Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md).
