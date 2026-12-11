# K06 / C09 — Bookmark & reading-list exchange handover (2026-12-11)

Card: `1d243` K06 (import key `ae2ac9f61e7bb312b825`). Scope: qualify the shipped
manual HTML bookmark/favourites/reading-list exchange. Continuous browser integration
stays a separately qualified adapter; no direct mutation of live browser databases.
This round is a verification-and-gap-closure pass over the shipped exchange in
`backend/app/services/browser_library.py` + connections store + `apps_api` endpoints +
Vault section, mirroring K04 (`6efca`) and K05 (`ae2f0`): it adds no store, schema,
provider, scheduler or capability entry, and `capabilities.py` / the capability matrix
are untouched (`qualified: False` regime unchanged; bookmarks are not an adapter
collection).

Board position: `1d243` keeps its physical Act-15 row but is semantically Wave-5,
C09 lane, parallel-safe (delivery-order amendments 2026-12-10 K03/K04/K05). K06
consumes the shipped `CollectionStore`/`SyncEngine.project_feed` contracts K04
qualified and follows K05's verification-over-existing-engine pattern; it touches no
installer, executor, scheduler or role system, so it has no edge to `791b3` (Act 13),
`22c21` (Act 14), `ec4f6` K03, `a46e5` K09, `55528` AV-03 or `a7e78` AV-04. No Act
16–28 card consumes K06. See the K06 amendment in
`docs/plans/UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`.

## Decision gate (subtask 0, recorded 2026-12-11)

No operator answers were attached to this round, so the plan's recommended defaults
are recorded explicitly here (the K04/K05 handovers set the precedent).

1. **Q1 closure standard — fixture-only (K04/K05 precedent).** No live browser,
   disposable-profile round-trip, account or browser-database access in this round;
   S7 below stays a pending operator-assisted checklist.
2. **Q2 `merged_into` export guard — adopted yes.** One-line guard in the pure
   `export_html` function with a regression test (subtask 3).
3. **Q3 skipped-links count — backend count only.** `import_html` now returns
   `skipped` (unusable anchors dropped by the parser); the UI text is unchanged
   this pass (subtask 1/2).
4. **Q4 empty/no-link file — keep silent 0, pin it.** Unlike `standard_handoff`
   (which rejects empty input), an empty or link-less bookmark file imports as
   imported=0/updated=0/matched=0 (subtask 2).
5. **Q5 selection in the UI — defer.** `selection` (`all|bookmarks|reading_list`)
   stays backend-only; the UI keeps posting `{html, source}` (subtasks 2/4/5).
6. **Q6 recorded limitations — accepted.** Favourite monotonicity, folder
   flattening to the three export buckets, and `ADD_DATE`/icon dropping are
   documented limitations, not fixes (subtasks 2/3, guides).
7. **Q7 reading_list out of the activity feed — accepted, pinned.** `project_feed`
   projects `mail/calendar/bookmarks/tasks` only (subtask 3).
8. **Q8 board edges — record only, keep the Act-15 row.** No rows moved.

`matched` semantics pinned: it counts every usable parsed row, including rows
filtered out by `selection`; `skipped` counts only unusable anchors (non-http(s),
credential-embedded, missing/empty href). The two never double-count a row.

## Subtask results

### Subtask 1 — parser fixture matrix

`backend/tests/test_browser_library.py` extended (Safari toolbar Favorites +
Reading List, Firefox nested Bookmarks Menu ▸ deep folders, Chrome Bookmarks Bar,
Edge/generic shapes, entity-escaped titles, sibling-folder leak check, duplicate
URL in one file, same URL as bookmark + reading-list, unsafe/missing-href
rejection, uppercase scheme/host normalisation, >5,000 rows and >2 MB rejection,
title behaviour). Findings pinned rather than "fixed" beyond Q2/Q3:

- Deep nesting and sibling-folder handling are correct as shipped (folders are
  the live ancestor stack at each anchor).
- The 2048-char guard in `handle_data` is a per-chunk stop, not a hard
  truncate: a 3,000-char single-chunk title is stored whole (pinned by
  `test_long_title_is_stored_not_truncated_at_2048`).
- Oversize is a byte bound (`len(html.encode())`), so multibyte text is
  measured in bytes; non-string `html` (None/int/dict/bytes) is rejected
  with the same "under 2 MB" error.

### Subtask 2 — import merge semantics

Pinned: idempotent re-import (0 imported **and** 0 updated for a
duplicate-free file); unedited title follows the new import, locally edited
title preserved (`title == import_title` check); folders/browsers union;
`read` flag survives re-import; deterministic IDs
`sha256(profile␀kind␀url)[:32]` stable per profile and distinct across
profiles; `selection` filter behaviour with matched/skipped semantics;
`store.save` rejects non-http(s) bookmark/reading-list URLs;
bookmarks are refused as a connection scope by `configure()` (not in
`PIM_KINDS`). Known quirks recorded honestly:

- Duplicate URL in one file: the second occurrence updates the fresh record,
  so the last title wins; repeating the duplicate file toggles the title and
  reports updates (non-idempotent for that input shape — pinned, not fixed).
- Favourite is monotonic on re-import (`or`): once favourited, a plain
  re-import never clears it (Q6 limitation).

### Subtask 3 — export round-trip (incl. the adopted guard)

Pinned: export→import into a fresh profile preserves kind/URL/favourite with
folders flattened to the three buckets; bucket correctness (favourites only
under Favorites, plain bookmarks only under Bookmarks, reading list only
under Reading List); title/URL escaping round-trips; an empty library exports
a valid Netscape file importing 0; records with unusable URLs are skipped on
export; `ADD_DATE`/icon attrs are dropped (Q6). **Fix (Q2):** `export_html`
now excludes `merged_into` records — previously a merged-away loser would
reappear in an export (the API layer and `project_feed` already filtered it);
regression test `test_export_excludes_merged_into_losers_regression`.

### Subtask 4 — API tests

New `backend/tests/test_browser_library_api.py` (9 tests) mirroring
`test_standard_handoff_api.py`: import 200 writes own-profile records
(including the `skipped` count); invalid source/selection/missing-html/
non-string-html/oversize/non-dict body → 400; unauthenticated → 401;
cross-origin mutation → 403; export 200 with `default-src 'none'` CSP +
attachment headers, own profile only; sync status still reports
`browser_mode: manual-file-exchange`. `apps_api.py` untouched. One pinned
asymmetry: malformed JSON surfaces as the raw `JSONDecodeError` from
`request.json()` (only service `ValueError`/`TypeError` become 400) —
documented here, shape unchanged.

### Subtask 5 — frontend pins

`frontend-vue/src/surfaces/system/VaultRecordsSurface.test.ts` extended
(9 tests): exchange section renders with the honest manual-exchange copy;
source default follows `/api/apps` platform (macOS→Safari, else Firefox);
import posts `{html, source}` (no `selection`) and shows
"N added · M updated. No browser settings were changed."; a >2 MB file is
rejected client-side without posting; backend error text surfaces in the
alert; export downloads `udos-bookmarks.html`; kind-toggle counts list only
the active kind; "Read locally" appears only on reading-list items and saves
the flag. Test file only — no `.vue` change, no `UCodeSurface.vue` touch.

### Subtask 6 — docs + qualification wording

`docs/guides/FILES_ON_LINUX.md` corrected (its "export stays with the apps"
line was wrong for bookmarks — uCore both imports and exports them, manually);
manual-exchange paragraph added to `docs/guides/CONNECT_ACCOUNTS_AND_SYNC.md`
(not a connection collection, browser owns sync, caps and flattening). K06
evidence line added to `CURATED_APPLICATIONS_CLEANUP_SPRINT_2026-11-09.md`
(K06 bullet) and the board-edge amendment recorded in
`UCORE_BACKLOG_DELIVERY_ORDER_2026-12-02.md`. `capabilities.py` and the
matrix untouched; `check_connection_capability_matrix.py --check` still passes.

### Subtask 7 — live pilot (deferred checklist, NOT run)

Operator-assisted, recorded here as pending (Q1 fixture-only standard):

- [ ] Disposable browser profile: export bookmarks from the browser → import here.
- [ ] Re-export `udos-bookmarks.html` → re-import into the disposable browser profile.
- [ ] Verify folders/favourites/reading-list survival in the browser's own importer

## Acceptance map

| K06 clause | Evidence |
| --- | --- |
| Manual HTML exchange is the boundary; browser owns sync | `browser_library` import/export + `browser_mode: manual-file-exchange` in sync status; `test_browser_sync_status_still_reports_manual_exchange`, Vault copy pin |
| Per-browser import (Safari/Chrome/Firefox/Edge/generic) | `test_safari_toolbar_favourites_and_reading_list`, `test_firefox_nested_bookmarks_menu_deep_folders`, `test_chrome_bookmarks_bar_is_favourite_and_edge_generic` |
| Unsafe links never imported | `test_unsafe_and_missing_href_anchors_rejected_and_counted`, `test_store_save_rejects_non_http_bookmark_urls`, export skip test |
| Merge: idempotent, edited titles kept, unions | `test_reimport_is_idempotent_zero_imported_zero_updated`, `test_unedited_title_follows_import_edited_title_preserved`, `test_folders_and_browsers_union_on_reimport`, `test_read_flag_survives_reimport`, `test_deterministic_ids_stable_and_profile_scoped` |
| Export round-trip; merged losers absent | `test_export_roundtrip_preserves_kind_url_favourite_flattens_folders`, `test_export_excludes_merged_into_losers_regression` |
| Endpoints profile+origin gated, honest headers | `test_browser_library_api.py` (9 tests) |
| UI: counts, honest copy, Read locally scope | `VaultRecordsSurface.test.ts` exchange tests (8 new) |
| Not a connection collection; feed scope | `test_bookmarks_are_not_a_connection_collection`, `test_project_feed_includes_bookmarks_excludes_reading_list` |

Limitations: fixture-only pass; live browser round-trip pending (S7); folder
flattening, favourite monotonicity, `ADD_DATE`/icon dropping, duplicate-URL
toggle and `matched` counting filtered rows are recorded behaviours above;
per-collection qualification unchanged (`qualified` stays `False`).

## Follow-ons (not this card)

- Live disposable-profile pilot (S7) → then dated limitation text if the
  operator wants it; continuous browser integration as a separately qualified
  adapter (AV-03/AV-04 territory if it ever becomes a live Linux/browser adapter).
- Selection picker in the Vault UI (Q5 deferred); skipped-count surfacing in
  the UI message (Q3 backend-only this pass); empty-file rejection parity with
  `standard_handoff` (Q4 kept silent-0).
- Reading-list content capture/fetching; near-duplicate URL reconciliation
  beyond exact cleaned-URL identity; Binder/Mission linking of bookmarks
  (W05 territory); role gating beyond the authenticated-profile check (K09).
- Rollback for this round: revert the three checkpoints; imported records are
  ordinary profile records removable via the existing records API. No
  migration, no state to unwind.

      (expect bucket flattening; record any browser-side losses as limitations).
