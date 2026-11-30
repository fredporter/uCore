"""Approvals ledger — cards reconciled against git reality, read-only.

Owner: uCore Engineering tooling. Lifecycle: called by ``GET /api/approvals``
and, later, by ``scripts/kanban_supervisor.py --reconcile``. This module never
writes: it reports what the card says versus what the repository proves.

Why it exists: a Cline card is a claim ("in review", "in progress"). The work
is real only when its patches are in main. Replayed commits carry different
hashes, so the comparison uses ``git cherry`` patch equivalence rather than
object identity.
"""
from __future__ import annotations

import json
import logging
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("ucore.approvals")

SCHEMA = "ucore.approvals.items/1"
CARD_COLUMNS = ("review", "in_progress", "backlog")
MAX_BOARDS = 25
MAX_CARDS = 500
GIT_TIMEOUT_SECONDS = 5


def _git(repo: Path, *args: str) -> str | None:
    """Run one bounded read-only git command; return stdout or None."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("git %s in %s failed: %s", " ".join(args), repo, exc)
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _default_ref(repo: Path) -> str:
    for candidate in ("main", "master", "origin/HEAD"):
        if _git(repo, "rev-parse", "--verify", "--quiet", candidate):
            return candidate
    return "HEAD"


def _dirty_paths(worktree: Path) -> list[str]:
    """Working-tree paths that differ from HEAD (porcelain v1)."""
    raw = _git(worktree, "status", "--porcelain")
    if not raw:
        return []
    paths: list[str] = []
    for line in raw.splitlines():
        if len(line) < 4:
            continue
        entry = line[3:].strip()
        if " -> " in entry:  # renames report both sides
            entry = entry.split(" -> ", 1)[1]
        if entry:
            paths.append(entry.strip('"'))
    return paths


def _card_facts(home: Path, task_id: str, repo: Path) -> dict[str, Any]:
    """Git facts for one card, or the reason there are none."""
    worktree = home / ".cline" / "worktrees" / task_id / repo.name
    if not worktree.is_dir():
        ref = _default_ref(repo)
        return {
            "worktree": None,
            "worktree_present": False,
            "branch": "",
            "head": "",
            "base": "",
            "main_ref": ref,
            "main_head": _git(repo, "rev-parse", "--short", ref) or "",
            "commits": 0,
            "applied": 0,
            "pending": 0,
            "main_ahead": 0,
            "dirty_paths": 0,
            "foreign_paths": [],
        }

    ref = _default_ref(repo)
    branch = _git(worktree, "rev-parse", "--abbrev-ref", "HEAD") or ""
    branch = "" if branch == "HEAD" else branch
    head = _git(worktree, "rev-parse", "--short", "HEAD") or ""
    base = _git(worktree, "merge-base", ref, "HEAD") or ""
    main_head = _git(repo, "rev-parse", "--short", ref) or ""

    commits = 0
    applied = 0
    pending = 0
    if base:
        count = _git(worktree, "rev-list", "--count", f"{base}..HEAD")
        commits = int(count) if count and count.isdigit() else 0
    cherry = _git(worktree, "cherry", ref, "HEAD")
    if cherry:
        for line in cherry.splitlines():
            if line.startswith("- "):
                applied += 1
            elif line.startswith("+ "):
                pending += 1

    ahead = 0
    if branch:
        ahead_raw = _git(worktree, "rev-list", "--count", f"HEAD..{ref}")
        ahead = int(ahead_raw) if ahead_raw and ahead_raw.isdigit() else 0

    touched: set[str] = set()
    if base:
        names = _git(worktree, "diff", "--name-only", f"{base}..HEAD")
        if names:
            touched = {line.strip() for line in names.splitlines() if line.strip()}

    dirty = _dirty_paths(worktree)
    foreign = sorted(path for path in dirty if path not in touched)

    return {
        "worktree": str(worktree),
        "worktree_present": True,
        "branch": branch,
        "head": head,
        "base": base[:12],
        "main_ref": ref,
        "main_head": main_head,
        "commits": commits,
        "applied": applied,
        "pending": pending,
        "main_ahead": ahead,
        "dirty_paths": len(dirty),
        "foreign_paths": foreign,
    }


def _state(facts: dict[str, Any]) -> str:
    if not facts.get("worktree_present"):
        return "no_worktree"
    if facts.get("commits", 0) == 0:
        return "not_started"
    if facts.get("pending", 0) == 0:
        return "landed"
    if facts.get("applied", 0) > 0:
        return "partial"
    return "pending"


def _flags(facts: dict[str, Any], state: str, column: str) -> list[dict[str, str]]:
    flags: list[dict[str, str]] = []
    if state == "landed" and column == "review":
        flags.append({
            "code": "landed_while_in_review",
            "detail": "Every patch is already in main while the card still asks for review.",
        })
    if facts.get("foreign_paths"):
        flags.append({
            "code": "foreign_paths",
            "detail": f"{len(facts['foreign_paths'])} dirty path(s) this round did not create.",
        })
    if facts.get("main_ahead"):
        flags.append({
            "code": "main_ahead",
            "detail": f"main has {facts['main_ahead']} commit(s) the card branch does not.",
        })
    if state == "no_worktree":
        flags.append({
            "code": "no_worktree",
            "detail": "No card worktree exists, so the card has no code yet.",
        })
    return flags


def _board_entries(home: Path, workspace: Path | None) -> list[tuple[str, Path, Path]]:
    """(board, repo, board.json) for boards whose repository is under the workspace."""
    root = home / ".cline" / "kanban" / "workspaces"
    index_path = root / "index.json"
    if not index_path.is_file():
        return []
    try:
        entries = json.loads(index_path.read_text())["entries"]
    except (OSError, ValueError, KeyError) as exc:
        log.warning("Kanban index unreadable: %s", exc)
        return []
    found: list[tuple[str, Path, Path]] = []
    for name, entry in sorted(entries.items())[:MAX_BOARDS]:
        repo = Path(entry.get("repoPath", "")).expanduser().resolve()
        board = root / name / "board.json"
        if workspace is not None and not repo.is_relative_to(workspace):
            continue
        if board.is_file():
            found.append((name, repo, board))
    return found


def list_approval_items(
    home: Path | None = None,
    workspace: Path | None = None,
    columns: tuple[str, ...] = ("review", "in_progress"),
) -> dict[str, Any]:
    """Return live cards reconciled against git. Read-only and bounded.

    ``columns`` defaults to the cards that can need a decision; pass
    ``("review", "in_progress", "backlog")`` to include quiet backlog rows.
    """
    home = (home or Path.home()).expanduser().resolve()
    workspace = (workspace or home / "Code").expanduser().resolve()
    wanted = tuple(name for name in columns if name in CARD_COLUMNS)
    now = datetime.now(tz=UTC)
    items: list[dict[str, Any]] = []

    for board_name, repo, board_path in _board_entries(home, workspace):
        try:
            board = json.loads(board_path.read_text())
        except (OSError, ValueError) as exc:
            log.warning("Board %s unreadable: %s", board_name, exc)
            continue
        for column in board.get("columns", []):
            column_id = column.get("id")
            if column_id not in wanted:
                continue
            for card in column.get("cards", []):
                if len(items) >= MAX_CARDS:
                    break
                task_id = card.get("id", "")
                if not task_id:
                    continue
                facts = _card_facts(home, task_id, repo)
                state = _state(facts)
                updated = int(card.get("updatedAt") or 0)
                age = max(0, int(now.timestamp() * 1000) - updated) // 1000
                items.append({
                    "card": task_id,
                    "board": board_name,
                    "title": card.get("title", ""),
                    "column": column_id,
                    "repository": str(repo),
                    "agent": card.get("agentId"),
                    "auto_review": bool(card.get("autoReviewEnabled")),
                    "auto_review_mode": card.get("autoReviewMode"),
                    "base_ref": card.get("baseRef"),
                    "age_seconds": age,
                    "state": state,
                    "flags": _flags(facts, state, column_id),
                    "checks": [],
                    "preview": {"status": "unavailable", "url": None},
                    **facts,
                })

    order = {name: index for index, name in enumerate(CARD_COLUMNS)}
    items.sort(key=lambda item: (order.get(item["column"], 99), -item["age_seconds"]))
    return {
        "schema": SCHEMA,
        "generated_at": now.isoformat(),
        "count": len(items),
        "items": items,
    }

