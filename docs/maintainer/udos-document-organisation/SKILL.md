---
name: udos-document-organisation
description: Maintain uDOS document ownership, folder structure, links and archive placement. Use for reorganising product guides, learning material, or vault documents.
---
# uDOS document organisation

Read the workspace contract and [storage architecture](../../ECOSYSTEM_STORAGE_ARCHITECTURE.md). Classify each item by owner and audience before changing its path.

| Material | Source of truth |
| --- | --- |
| Product guides and learning material | Owning repository docs in uCore, uCode or uCodePlus, indexed in Documentation |
| Shared seed data, standards and Sonic device catalogue | One Wizard-maintained global-knowledge repository. Use the existing knowledge-curation skill for canon proposals. |
| Personal documents, Binders and drafts | One Git-backed User Vault |
| Collaborative or published documents | Individual Git-backed vaults in Shared or Public |

1. Inventory the scoped paths, current Git revision, document IDs and incoming links. Classify duplicates as canonical source, intentional mirror, historical copy or candidate for consolidation.
2. Edit the owning source. For a move, preserve stable IDs, headings used by inbound links, assets and edition references. Update navigation and inbound links or preserve a compatibility route where callers depend on the old path.
3. Verify that product or learning pages can still be opened from Documentation using the sibling `udos-documentation-index` skill. For vault material, preserve Binder ownership, history and visibility. Confirm where a moved item can be found.
4. Record changed paths, link checks and unresolved owners on the relevant card. Use uFlow grants for user runs. Archiving and publishing require an authorised GitHub destination. Verify restoration before local offload.

Keep personal and Shared inputs within the requested scope. Apply proposed canon changes through the Wizard review path.
