# Bangle Editor Upgrade Sprint — disposition (card `67f9a`)

Owner: uCore Engineering. Umbrella card `67f9a` (Act 6) with phase cards
`15754` P1, `6d418` P2, `3bb0c` P3, `1c160` P4, `9a806` P5, `b4a80` P6.
Verified against `main` at `2588d4c` in the primary checkout. This round is a
bounded verification/gap-closure pass (the K05/`780ec` pattern): the sprint
doc describes files as NEW that already exist and are mostly wired. Deferred
work stays with the phase cards (see "Remaining gaps").

Working assumptions adopted for this pass (operator decisions Q1–Q8 in the
plan round were not answered in this session; each is the plan's
recommendation and is recorded here so dissent is easy):

- **Q1 board order:** edges recorded in the delivery-order amendment; no
  board rows moved by code.
- **Q2 canonical path:** workflow-store/`EditorPanel`-props (live today via
  `WorkflowSurface` → `workspace.saveFile`) is canonical. The dead
  `useEditorSurface.saveContent` TODO is removed (zero callers; persistence
  already flows through the workspace store).
- **Q3 sidebar:** keep global `FilepickerSidebar`; `WorkspaceTree` mounting
  stays with `15754`.
- **Q4 pills:** wire the built `FrontmatterPills` into the header (S3).
- **Q5 BrowserUI:** deferred to `1c160` (additive "open in editor" action).
- **Q6 archive:** implement as a workspace move to an `/Archive` folder
  (creating it if absent), falling back to the existing toast when there is
  no workspace file to move.
- **Q7 synthesis destination:** the selected file's folder, from both entry
  points (S4).
- **Q8 raw HTML:** convert-and-discard in the document body — no
  `_html_source` in frontmatter (multiline breaks the subset YAML parser).
  The scrape endpoint keeps its local-first arbitrary-URL behaviour; SSRF
  hardening stays deferred. Summarize's sentence-extraction fallback is
  acceptable when no AI provider responds (already surfaced via `fallback`).

## Per-phase disposition

| Phase | Exists | Wired into live UI? | Gap closed this round / remaining |
|---|---|---|---|
| P1 Workspace Tree (`15754`) | `WorkspaceTree.vue`, `WorkspaceTreeNode.vue`, `stores/workspace.ts`, backend `editor_api.py` + `workspace_files`, routes registered, `backend/tests/test_workspace_files.py` | No — orphaned; live sidebar is `FilepickerSidebar.vue` in `AppShell.vue` | Deferred to `15754` (Q3). Verified present; workspace store is the live save path |
| P2 Frontmatter pills (`6d418`) | `utils/frontmatterParser.ts`, `FrontmatterEditor.vue`, `FrontmatterPills.vue` | Editor modal yes; `FrontmatterPills.vue` orphaned (header showed read-only spans) | **S3**: editable pills wired into `EditorPanel` header |
| P3 Toolbar (`3bb0c`) | `EnhancedBangleToolbar.vue` + `ToolbarButton/Section`, used by `MarkdownEditor.vue` (Bangle prose, CodeMirror fallback) | Mostly; `copy-binder` and `archive` fell through to a generic toast | **S1**: `copy-binder` posts to `/api/editor/save-to-binder`; `archive` moves file to `/Archive`. "Outline" toggles ResearchPanel (kept; recorded) |
| P4 BrowserUI (`1c160`) | `WebScraperModal.vue`, `utils/webScraper.ts:buildResearchDocument`, `BrowserUISurface.vue` (2,084 lines, own side editor) | No — orphaned | Deferred to `1c160` (Q5); touches the large surface, needs its own pass |
| P5 Web import (`9a806`) | `utils/htmlToMarkdown.ts` (DOMParser; tables/images/links; strips nav/ads) | No — zero callers; backend `_extract_article` stripped tags to plain text, HTML truncated at 4,000 chars | **S2**: backend returns bounded full HTML (200,000 chars); insert/create paths convert via `htmlToMarkdown` with plain-text fallback |
| P6 Research tools (`b4a80`) | `ResearchPanel.vue`, `SummarizeModal` → `POST /api/editor/summarize`, `CombineResearchModal` + `researchSynthesis.ts`, `CitationModal` + `citationGenerator.ts`, variants via `documentVariant.ts` | Yes, with rough edges | **S4**: recursive `researchFiles` flatten; single synthesis destination (selected-file folder) from both entry points. No new store |

Stale artefacts dispositioned in S5: `docs/BANGLE_EDITOR_USER_GUIDE.md`
overclaims corrected; `frontend-vue/src/tasks/bangle-upgrade.tasks.ts`
marked superseded historical reference (header only, no deletion).

## Subtasks and checkpoints

- S0 disposition record (this document + delivery-order amendment) — C1
- S1 toolbar dead buttons + Q2 `saveContent` removal — C2
- S3 frontmatter pills — C2
- S4 P6 consistency fixes — C2
- S2 formatted web import — C3
- S5 docs reconciliation — C4
- S6 verification + this handover completed — C4

Out of scope for this round (deferred to phase cards, per plan): BrowserUI
"Open in Bangle" action; mounting `WorkspaceTree` in `EditorPanel`;
selection-based summarize; citation-at-cursor; pill drag-reorder;
`_html_source` storage; `useResearchStore`; new backend endpoints; SSRF
hardening of `handle_scrape_web`; virtualized tree rendering. No edit to
`UCodeSurface.vue`.

## Verification (S6, run in this session)

- `cd frontend-vue && npm run type-check` — `vue-tsc --noEmit` exits 0.
- `cd frontend-vue && npm run test` — 96 files / 375 tests passed (includes the
  new `editorActions`, `FrontmatterPills`, `EditorPanel`, `ResearchPanel`,
  `htmlToMarkdown`, `webScraper` suites). Targeted editor suites also green.
- `cd frontend-vue && npm run audit:actions` — 1,237 controls, `missing: 0`,
  `unresolvedHandlers: []` (inventory regenerated and committed with C4).
- Backend: `pytest backend/tests/test_editor_api.py
  backend/tests/test_workspace_files.py backend/tests/test_health.py` —
  18 passed (`test_health` asserts `/api/editor/workspace` + `/files` routes;
  `test_editor_api` covers `_extract_article` and the HTML bound).
- Manual hand-check (scripted equivalents via component tests; no live
  browser session in this round): pill edit → `update:content` serialization;
  toolbar Copy-to-Binder posts the serialized document; Archive moves the
  selected file to `/Archive`; scrape fixtures (news/docs with table, images,
  code) convert with formatting intact and fall back to link+description;
  Combine creates in the selected folder from both entry points. Live
  visual checks (scrape a real news article in `/workflow`) remain for
  `a10c2`/operator hand-check.

Checkpoints: C1 `2352552` (disposition) · C2 `f772615` (pills + toolbar +
research consistency) · C3 `47ec7c3` (formatted web import) · C4 this commit
(docs reconciliation + verification record).
