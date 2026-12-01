# Repository cleanup

## uCode+ rename

**Complete · 1 December 2026.** `fredporter/uVector` was renamed in place to
`fredporter/uCodePlus`; the old URL resolves to the same repository (`gh repo view
fredporter/uVector` reports `name: uCodePlus`, same `pushedAt`) and `git ls-remote`
shows `main` at `1d405d9`. `~/Code/uCodePlus` and `~/Code/uCode+` are one checkout —
`uCode+` is a symlink to `uCodePlus` — with `origin` on the new URL and a clean tree
at `1d405d9`. The dirty checkout was preserved by committing the After Hours plan as
its own commit (`1d405d9 docs: plan the After Hours Teletext collection`).

uCore now resolves the repository by one name. `backend/app/api/vector_api.py`
derives `UCODEPLUS_REPO` once instead of five separate `exists()`-tested path
fallbacks; `app/services/uvector_bob.py` (which pointed at the now-absent `uVector`
directory with **no** fallback), `app/api/dispatch_api.py`,
`app/snackbar/modules/launchers.py`, `app/api/routes.py` and `app/services/docs_mirror.py`
name `uCodePlus`; `source_of_truth` reports `uCodePlus`. The Developer surface skips
symlinked aliases, so one repository has one entry instead of `uCode+` beside
`uCodePlus`.

Engine identifiers are unchanged: the `uvcore` binary, the `uvector_*.py` modules, the
`ucode_plus` extension id and the `uvcore-extension.json` manifest keep their names.
`docs/documentation_api.py` still maps a published `udos-docs/docs/uVector/` prefix,
which is an upstream documentation path rather than this checkout. `uCode2` stays
historical source: compare its CLI, fixtures and consumers with the migrated
implementation before retiring the remaining references.

## Public extension preparation

| Extension | Local evidence | Remaining |
| --- | --- | --- |
| SnackMachine | Three tests passed on the committed snapshot. Wheel built offline and installed in a fresh Python 3.12 environment. `smx --help` worked. | Review the uncommitted launcher change separately. Confirm licence notice and review tracked content for private material. |
| uCore-Google | Eight tests passed after isolating the mirror ledger per test. Wheel built offline and installed in a fresh Python 3.12 environment. Service import and construction worked. | Confirm licence notice, review private data and OAuth configuration, and qualify live integration separately. |

A redacted Gitleaks scan of all locally available refs returned no findings for either extension. Remote-only refs and non-secret private materials still need review. Both packages declare MIT and neither checkout tracks a standalone LICENSE file. Publish from a reviewed revision after completing those checks.

## Legacy ownership

| Repository | Current owner or next check |
| --- | --- |
| uFlow | uCore registers bundled `app.flow`. Review archived cross-product workflow recipes before marking the standalone repository retired. |
| uKnowledge | uCore registers bundled `app.knowledge`. Keep the separate global-knowledge content corpus active. Check legacy indexing and contribution coverage. |
| udos-identity | uCore registers bundled `app.identity`. Verify profile variables, story forms and WordPress role mapping before retiring legacy code. |
| udos-budget | Review metering, limits and reconciliation with uCore's OpenRouter budget work. |
| udos-vaults | Compare Obsidian setup and vault verification with current uCore seed and configuration flows. |
| udos-agents | Check active package consumers and retain any unique contracts or tests. |
| wpmudev-agent | Keep private and review deployment access material independently. |

GitHub API access from Codex was unavailable. Remote naming, visibility, archive status and dependencies need live confirmation before changing settings.
