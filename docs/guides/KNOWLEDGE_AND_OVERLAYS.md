# Find knowledge and manage overlays

There are three things a reader can be looking at, and confusing them is the usual cause of
"my edit disappeared".

| Layer | What it is | Who can change it |
| --- | --- | --- |
| Installed canon | Global Knowledge as shipped; the offline baseline | Wizard, through a reviewed edition |
| Shared collection | A collection an owner maintains for others | Its owner |
| Vault overlay | Your own notes and edits | You |

Installed canon is read-only to ordinary runtime writes. Put personal edits in your Vault, or in
a Shared collection you manage; do not attempt to rewrite the installed copy.

## Find

1. Open **Knowledge**. It reads the installed Global Knowledge baseline plus any Shared or Vault
   overlay that is present.
2. Search the library rather than the whole disk. Whole-vault scans and archived engineering
   reports are deliberately excluded from the learning catalogue.
3. Open a document in the right-hand reading drawer. Expand it to full screen when you need the
   whole page; Escape closes full screen without closing the document, and the library restores
   the control you opened.
4. Read the properties panel rather than raw frontmatter. YAML frontmatter is stripped from the
   prose and shown as pills, so the text you read is the text that was written.

## Keep layers separate

- A copy that you own can be edited freely; a Shared collection changes only through its owner.
- Canon changes are proposals until a Wizard reviews them. Submitting a correction is normal;
  editing canon in place is not.
- Reading offline is expected. Failure to reach a provider is reported, never papered over by a
  silent fallback to the network.

## Where the contract lives

- Offline library architecture, retained for provenance:
  [uKnowledge offline library architecture](../UKNOWLEDGE_OFFLINE_LIBRARY_ARCHITECTURE.md).
- Reader behaviour record: [Knowledge and reading alignment](../plans/KNOWLEDGE_READER_ALIGNMENT_2026-11-09.md).
- Storage roots and boundaries: [Ecosystem storage architecture](../ECOSYSTEM_STORAGE_ARCHITECTURE.md).
