---
name: udos-documentation-index
description: Audit and repair the uCore Documentation library index, navigation, search and reader routes for uCore, uCode and uCodePlus.
---
# uDOS Documentation indexing

Use the owning repository Markdown as input. The index is rebuildable. Check [the index and reader routes](../../../backend/app/surfaces/documentation_api.py) first. Global knowledge seed data and the Sonic device catalogue have their own ownership and indexing paths.

1. Reproduce the issue in the correct view. Read `GET /api/docs/repo-docs` for repository discovery, `GET /api/docs/wiki/tree` for reader navigation, and `GET /api/docs/wiki/search?q=...` for search. Verify the result opens through `GET /api/docs/content` using the source and path returned by the tree. Use `GET /api/docs/courses` for uCode tutorials. Check the active route implementation for its payload shape and classification rules.
2. Trace the path from its source checkout to the failing view. Check root configuration, section grouping, archive exclusions, frontmatter used by that view, stale paths and conflicting display titles. Fix the source or the responsible consumer. When the issue is a mirror, inspect `backend/app/services/docs_mirror.py` and the read-only mirror status before refreshing it.
3. Compare outcomes before and after. Check a representative item in each changed root, a moved or renamed item, and an archived item that should be excluded from repository discovery. Verify search, navigation and opening content separately. Use disposable roots or existing fixtures for route changes. Run `backend/.venv/bin/python -m pytest backend/tests/test_docs_mirror.py -q` from uCore for mirror changes.
4. Record roots, affected URLs, counts, missing or duplicate entries, verification and any follow-up. Use the existing publication workflow when a change is explicitly approved for release.

Use read-only checks for diagnosis. Mirror push and publishing require the applicable grants.
