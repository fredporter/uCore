# Exchange files on Linux

uCore on Linux hosts the workspace; it does not take ownership of other applications' accounts
or data. Bookmarks, contacts (`.vcf`), and calendar/tasks (`.ics`) are the file types uCore
itself imports; export stays with the apps that own the data.

## Bookmarks

1. Open **Apps**.
2. Choose import or export for bookmark HTML.
3. Import writes into the collection you select; export writes a standard bookmark HTML file at
   the destination you choose.
4. Verify the imported titles and folders before trusting a large export. A browser-specific
   folder layout may be flattened on import.

## Mail and calendar accounts

Evolution and Thunderbird keep managing their own accounts. uCore does not become the mail
store, and it does not import a client's account database. A live Linux adapter
(CardDAV/CalDAV/IMAP or app-database access) is deferred after AV-03 (`55528`) and
AV-04 (`a7e78`) on a real Linux host; the `.vcf`/`.ics` file import below is the
current boundary. The live adapter is not available today and is not qualified
on any host yet.

## Contacts and calendar file import

1. In Evolution, Thunderbird, GNOME Contacts or GNOME Calendar, export the items you want
   to share: contacts as a `.vcf` (vCard) file, events/tasks as an `.ics` (iCalendar) file.
2. Open **Snackbar → Contacts & calendar file import**, choose the file, and import.
3. Imported contacts, events and tasks land in this profile's collection (Vault/Feeds),
   deduplicated by their `UID` — importing the same file again creates nothing new.
   Items without a `UID` are deduplicated by content.

Limits: this is an import only (no export, no writeback, no live sync). Recurring items,
attachments, and files over 2 MB are rejected with an explanation rather than imported
partially. Export a single non-recurring item if you hit the recurrence limit.

## Sync

Check the workspace's adapter status before configuring sync. The Linux platform addon is an
optional extension, gated to `platform: linux`; when it is not loaded, host notifications and
desktop integration are unavailable and the surface reports that rather than degrading silently.

- Platform addon status: see the [extension register](../EXTENSION_REGISTER.md) (`ucore-linux`).
- Environment repair: [Backend environment ownership and recovery](BACKEND_ENVIRONMENT.md).
