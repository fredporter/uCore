# Documentation reader, Knowledge index and shared reader alignment

Implemented 3 December 2026 in `uCore/frontend-vue`.

## Purpose

Bring every tab of `/documentation` onto the USX Prose contract, give the
Knowledge landing page a real index, add a Documentation navigation rail, and
reuse the uCode user-guide reading drawer for the BBC BASIC software library.
No `~/Public/global-knowledge` canon file changed.

## What changed

| Area | Change |
| --- | --- |
| Prose contract | `markdownRenderer` emits `.usx-callout*`; `DocumentArticle` renders `.usx-prose`, `.usx-frontmatter-card/chip` and `.wiki-citation[data-source="web"]`; `DocumentProperties` uses the frontmatter contract; the legacy `.md-callout` styles were removed. |
| Knowledge reader | `LocalWikiReader` drops its bespoke prose typography (including Berkeley Mono) and uses `.usx-prose`; links use `.wiki-link`, citations use `.wiki-citation`; the article measure now aligns the title, metadata and body. |
| Knowledge index | New `panels/KnowledgeIndex.vue` renders the layer summary (Vault/Shared/Canon), the canon topic cards with document counts, root guides, search shortcuts, browse, refresh and the advanced knowledge-layer action. |
| Documentation tab | New `panels/DocumentationSidebar.vue` and `DocumentationTreeNode.vue` render the repository documentation tree with a filter and an “On this page” outline. Selection is deep-linkable through `?tab=udos&source=…&path=…`; the compiled `UDOS_DOCUMENTATION.md` remains the offline overview. |
| Shared reader | The user-guide side panel moved into `skills/molecules/DocumentReaderDrawer.vue`, with prose and code modes, full-screen, previous/next and focus handling. |
| uCode library | `SoftwareLibraryPanel` builds a reading queue (`libraryReading.ts`) from learning notes, source and compatibility evidence, and opens it in the same drawer. BBC BASIC Lab now offers “Read source in reader”. The library sidebar also received an explicit 280px width and wrapping so its controls no longer clip. |

## Verification

- `pnpm exec vitest run` — 73 files / 273 tests pass.
- `pnpm type-check` — clean.
- `pnpm build` — clean.
- Visual captures at `frontend-vue/test-results/visual/2026-12-03/` cover
  Knowledge, uCode, Documentation and the Library at desktop and narrow
  widths; the library source drawer was also exercised in Chromium.
- `python3 scripts/check_content_contract.py` reports the existing
  `UCodeSurface` / `ReferenceLibraryPanel` colour findings; no finding names a
  file changed by this work.
- No path changes were introduced, so the home-path policy check was not
  required.
