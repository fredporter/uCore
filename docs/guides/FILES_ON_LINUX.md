# Exchange files on Linux

uCore on Linux hosts the workspace; it does not take ownership of other applications' accounts
or data. Bookmarks, contacts (`.vcf`), and calendar/tasks (`.ics`) are the file types uCore
itself imports. For contacts and calendar/tasks, export stays with the apps that own the data;
for bookmarks, uCore also exports (see below).

## Bookmarks

Bookmarks are the one collection uCore both imports **and** exports, as a manual file exchange
(K06 / C09): your browser keeps owning its account and continuous cloud sync — uCore never
reads or mutates a live browser database, and bookmarks/favourites/reading-lists are never a
connection collection. Continuous browser integration would be a separately qualified adapter.

1. Open **Vault** (Bookmarks and reading lists), or **Apps** for the Safari/Chrome/Firefox rows.
2. Choose import or export for bookmark HTML. Import accepts Safari, Chrome, Firefox, Edge and
   generic Netscape-format exports (Safari exports can include Reading List).
3. Import writes records into your own profile collection; export downloads a standard
   `udos-bookmarks.html` (Bookmarks / Favorites / Reading List buckets) for manual import into
   a browser. No browser settings are changed either way.
4. Limits: files are capped at 2 MB and 5,000 links; only http/https links without embedded
   credentials are imported (anything else is counted as skipped, not imported silently).
   Verify the imported titles and folders before trusting a large export: folder structure
   flattens to the three export buckets, a once-favourited link stays favourited on plain
   re-import, and `ADD_DATE`/icon attributes are not kept. Reading-list records show in Vault
   with a local "Read locally" flag; they are not projected into the activity feed.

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
