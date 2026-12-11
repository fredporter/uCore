# Bangle Editor User Guide

The Bangle Editor is uCore's sovereign, local-first markdown authoring environment. It provides structured metadata editing, rich formatting, web research integration, citation generation, and Binder publishing while preserving markdown portability.

---

## 1. Workspace Tree & Navigation

Open files from the global file sidebar (`FilepickerSidebar`) in the app shell; files open in the Markdown editor (`EditorPanel`) via the workflow surface. The `WorkspaceTree` sidebar component exists in the editor molecule folder but is not mounted in the live layout — wiring it in is deferred to phase card `15754` (see `docs/handovers/BANGLE_DISPOSITION_2026-12-11.md`).

- **Browsing & Expansion**: Click any folder chevron to expand or collapse subdirectories.
- **File Selection**: Click a document to load it into the editor. Active files are highlighted with a distinct indicator.
- **Context Menus**: Right-click on files or folders to create new documents, rename, or delete items safely.
- **Search & Filtering**: Use the top filter input to filter files by filename or tag matching in real time.

---

## 2. Frontmatter Metadata Editor

Bangle stores structured metadata in YAML frontmatter at the top of your markdown files. The interactive Frontmatter Editor allows you to inspect and modify metadata without typing raw YAML syntax.

```markdown
---
title: "Sovereign Computing Architecture"
author: "Engineering"
tags: ["system", "release", "architecture"]
status: "published"
date: "2026-09-09"
---
```

- **Pill Display**: Frontmatter fields appear as editable cells (`FrontmatterPills`) in the document header above the editor.
- **Field Editing**: Click a cell's edit action to edit its value inline (Enter confirms, Esc cancels); the remove action deletes the field. Full edits (including YAML tab and presets) remain available from the **Edit document properties** (tune) button.
- **Tag Management**: Edit the `tags` field inline (comma-separated). Drag-reordering pills is not implemented.
- **Validation**: `validateYaml` reports malformed, duplicate, and incomplete fields with line numbers; edits roundtrip through `parseDocument`/`serializeDocument` without body loss.

---

## 3. Enhanced Formatting Toolbar

The authoring toolbar floats or docks above the editor pane, adapting responsively across desktop, tablet, and mobile displays.

### Formatting Controls
- **Headers**: Choose a heading level (H1–H6) from the toolbar dropdown. There is no `Ctrl+Alt+1..3` heading shortcut.
- **Inline Styling**: Bold (`Cmd+B` / `Ctrl+B`), Italic (`Cmd+I` / `Ctrl+I`), Underline (`Cmd+U` / `Ctrl+U`), Link (`Cmd+K` / `Ctrl+K`), Strikethrough, inline code (toolbar button).
- **Lists**: Bullet lists and numbered lists from the toolbar.
- **Blocks**: Blockquotes, code blocks, horizontal rules, tables, callouts, and footnotes from the toolbar.
- **Responsive Collapse**: On compact viewports, auxiliary tools tuck into an overflow menu (`...`) to preserve vertical screen real estate.

---

## 4. Web Research & Scraper Integration

Bangle connects directly to uCore's governed scraper service to ingest research notes directly from web sources.

1. **Trigger Scraping**: Click the **Scrape / Research** button in the toolbar or open the scraper drawer.
2. **Enter URL**: Provide any target article, blog post, or documentation URL.
3. **Structured Ingestion**: The backend scraper returns the page title, meta description, plain-text extraction, and bounded raw HTML. The client converts the HTML to formatted markdown via `htmlToMarkdown` (headings, emphasis, links, lists, tables, images, code blocks; nav/header/footer/ads stripped), falling back to the plain-text extraction when conversion yields nothing. Raw HTML is not stored in the document.
4. **Draft Insertion**: Choose **Insert here** to insert the formatted content into the current document, or **Create document** to save a new research note (`type: research` frontmatter) under `/research`. If the scrape fails, the link and description are captured instead.

---

## 5. Research Combining & Document Variants

When working across multiple research sources or drafting multi-audience versions, use Bangle's synthesis tools.

### Combining Research Notes
- Open **Combine research** from the toolbar, or select two or more research docs in the Research panel and choose **Combine Research**.
- Choose a synthesis format: **Report**, **Evidence list**, or **Venn comparison**.
- The synthesis is created in the selected file's folder from either entry point.

### Managing Document Variants
Create specialized versions (e.g. executive summary, technical specification, slide deck) without duplicating core content:
- Variants are separate files linked by frontmatter (`id`, `parent`, `variant_of`, `variant_created`, `status: draft`) — there are no `<!-- variant -->` delimiters.
- Use **Create variant** in the toolbar (or `createVariantDocument()`) to spin off an isolated variant file.
- Use `syncVariantMetadata()` to propagate shared metadata from the parent back into a variant (identity/relationship fields are preserved).

---

## 6. Citation Generation & Provenance

Bangle provides citation formatting conforming to academic and sovereign documentation standards.

### Supported Citation Formats
- **APA**: `Author. (Year). Title. Site. URL`
- **MLA**: `Author. "Title." Site, Year, URL. Accessed Date.`
- **Chicago**: `Author. "Title." Site. Year. URL.`
- **Markdown Footnote**: `[^1]: [Title](URL) by Author — Site, accessed Date.`
- **uKnowledge Callout**:
  ```markdown
  > [!NOTE] Citation: Title
  > Provenance: [Site](URL)
  > Author: Name | Published: Date
  ```

### Adding a Citation
1. Click **Insert citation** in the toolbar (Research section). There is no `Cmd+Shift+C` shortcut.
2. The citation is generated from the document's frontmatter source metadata.
3. Select your desired citation format from the dropdown.
4. Click **Insert** to append the formatted citation to the document.

---

## 7. Exporting to Binder & Presentations

- **Binder Export**: **Copy to Binder** in the toolbar's Document section (or **Copy to Binder** in the Research panel) posts the serialized document to the backend Binder API (`POST /api/editor/save-to-binder`, payload `{ title, content, source: "markdown-editor" }`).
- **Archive**: **Archive** in the same section moves the selected workspace file into `/Archive` (created on first use).
- **Slide Presentation (Marp)**: Delimit slides with `---` dividers. Bangle renders slides in real time using the Marp renderer for instant full-screen presentations.

---

## 8. Keyboard Shortcuts Reference

Handled inside the editor pane (`MarkdownEditor.onEditorKeydown`); `Cmd` on macOS, `Ctrl` elsewhere. Headings are chosen from the toolbar dropdown — there are no heading digit shortcuts, and no citation/combine shortcuts.

| Command | Shortcut |
| :--- | :--- |
| **Bold Text** | `Cmd/Ctrl + B` |
| **Italic Text** | `Cmd/Ctrl + I` |
| **Underline** | `Cmd/Ctrl + U` |
| **Insert Link** | `Cmd/Ctrl + K` |
| **Toggle prose/code mode** | `Cmd/Ctrl + Shift + M` |
| **Undo / Redo** | `Cmd/Ctrl + Z` / `Cmd/Ctrl + Shift + Z` |
