"""Developer API — local repo discovery and workspace file listing (read-only).

Mutating endpoints (file writes, staging, commits, operations, commands, chat)
have been retired. Read-only endpoints remain for external inspection.
"""
from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from aiohttp import web

from app.core.settings import settings
from app.services.developer_commands import get_developer_command_manager
from app.services.developer_operations import get_developer_operation_manager
from app.utils.config_loader import load_developer_repo_policy

# ─── File discovery constants (stable, not policy-driven) ────────

ALLOWED_EXTENSIONS = {
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".txt",
    ".csv",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".css",
    ".sh",
    ".toml",
}
IGNORED_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
}
MAX_PREVIEW_BYTES = 200_000
MAX_SEARCH_RESULTS = 100


class FileConflictError(RuntimeError):
    """Raised when a file changed after the editor loaded it."""


class DiffConflictError(RuntimeError):
    """Raised when a reviewed diff changed before a hunk was staged."""


# ─── Policy loader (lazy, cached once loaded) ────────────────────

_policy_cache: dict[str, Any] = {}


def _policy() -> dict[str, Any]:
    """Return the repo classification policy, loading from config once."""
    if not _policy_cache:
        loaded = load_developer_repo_policy()
        _policy_cache.update(loaded)
    return _policy_cache


def _vault_non_code_roots() -> tuple[Path, ...]:
    """Build absolute Paths for vault/doc root directories from policy."""
    home = Path.home()
    policy = _policy()
    roots = policy.get("vault_non_code_roots", [])
    paths: list[Path] = []
    for raw in roots:
        expanded = Path(raw).expanduser()
        if not expanded.is_absolute():
            expanded = home / expanded
        paths.append(expanded)
    if not paths:
        # fallback — the configured canonical roots from settings
        configured = settings.vault_paths()
        return (
            configured["user"],
            configured["shared"],
            configured["public"],
        )
    return tuple(paths)


def _is_within_path(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


def _looks_like_doc_library(repo_path: Path) -> bool:
    name = repo_path.name.lower()
    policy = _policy()
    if name in policy["vault_doc_name_hints"]:
        return True

    doc_marker_dirs = policy["doc_marker_dirs"]
    if any((repo_path / marker).exists() for marker in doc_marker_dirs if marker != "docs"):
        return True

    tracked_files = _git_output(repo_path, "ls-files").splitlines()
    if not tracked_files:
        return False

    scan_limit = policy["scan_limits"]["max_git_files_to_scan"]
    doc_exts = policy["doc_file_extensions"]
    code_exts = policy["code_file_extensions"]
    code_marker_files = policy["code_marker_files"]
    threshold = policy["doc_only_threshold"]

    doc_files = 0
    code_files = 0
    for rel in tracked_files[:scan_limit]:
        rel_path = Path(rel)
        suffix = rel_path.suffix.lower()
        if suffix in doc_exts:
            doc_files += 1
        if suffix in code_exts or rel_path.name.lower() in code_marker_files:
            code_files += 1
            if code_files >= 3:
                return False

    return doc_files >= threshold["min_doc_files"] and code_files <= threshold["max_code_files"]


def _has_code_markers(repo_path: Path) -> bool:
    policy = _policy()
    code_marker_files = policy["code_marker_files"]
    code_marker_dirs = policy["code_marker_dirs"]

    if any((repo_path / marker).exists() for marker in code_marker_files):
        return True
    if any(
        (repo_path / marker).exists() and (repo_path / marker).is_dir()
        for marker in code_marker_dirs
    ):
        return True
    return False


def _classify_repo(repo_path: Path) -> str:
    """Classify a repo as core, extension, project, or vault_or_docs."""
    policy = _policy()
    name = repo_path.name.lower()

    # Core: system repos + required extensions
    if name in policy["system_repos"] or name in policy.get("core_repos", []):
        return "core"

    # Extensions: udos-* plugins
    if name in policy.get("extension_repos", []) or name.startswith("udos-"):
        return "extension"

    # Vault/doc libraries
    for root in _vault_non_code_roots():
        if _is_within_path(repo_path, root):
            return "vault_or_docs"

    if _looks_like_doc_library(repo_path):
        return "vault_or_docs"

    # Projects: has code markers, not core or extension
    if _has_code_markers(repo_path):
        return "project"

    return policy.get("fallback_kind", "project")


def _to_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _git_output(repo_path: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def _github_json(repo_path: Path, *args: str) -> tuple[Any, str | None]:
    """Run a read-only gh query and classify failures without exposing stderr."""
    try:
        result = subprocess.run(
            ["gh", *args],
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except FileNotFoundError:
        return None, "cli_missing"
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except OSError:
        return None, "unknown"
    if result.returncode != 0:
        diagnostic = result.stderr.lower()
        if result.returncode == 4 or any(
            marker in diagnostic for marker in (
                    "http 401", "bad credentials", "authentication required",
                    "gh auth login", "not logged in", "no auth",
            )
        ):
            return None, "auth"
        if any(
            marker in diagnostic for marker in (
                    "i/o timeout", "connection timed out", "context deadline exceeded",
            )
        ):
            return None, "timeout"
        if any(
            marker in diagnostic for marker in (
                    "could not resolve host", "no such host", "error connecting to",
                    "network is unreachable", "connection refused", "connection reset",
                    "temporary failure in name resolution",
            )
        ):
            return None, "network"
        return None, "unknown"
    try:
        return json.loads(result.stdout), None
    except json.JSONDecodeError:
        return None, "unknown"


def _repo_github_status(repo_name: str, branch_view: str = "working") -> dict[str, Any]:
    """Return the GitHub/Actions state used by the Developer surface."""
    repo_path = _repo_path(repo_name)
    branch = _git_output(repo_path, "rev-parse", "--abbrev-ref", "HEAD") or "unknown"
    repository, repository_error = _github_json(
        repo_path,
        "repo",
        "view",
        "--json",
        "nameWithOwner,url,defaultBranchRef",
    )
    if not isinstance(repository, dict):
        return {
            "repo": repo_name,
            "configured": False,
            "branch": branch,
            "error": "GitHub CLI is unavailable, unauthenticated, or the remote is not on GitHub",
            "error_code": repository_error or "unknown",
        }

    if branch_view == "default":
        default_ref = repository.get("defaultBranchRef")
        name = default_ref.get("name") if isinstance(default_ref, dict) else None
        branch = name if isinstance(name, str) and name else "unknown"
    if branch in {"HEAD", "unknown"}:
        return {
            "repo": repo_name, "configured": True, "branch": branch,
            "repository": repository, "pull_request": None, "runs": [],
            "runs_available": False,
            "error": "No branch is available for this view.",
            "error_code": "branch_unavailable",
        }

    runs, runs_error = _github_json(
        repo_path,
        "run",
        "list",
        "--branch",
        branch,
        "--limit",
        "5",
        "--json",
        "databaseId,workflowName,status,conclusion,headBranch,headSha,event,createdAt,url",
    )
    prs, _ = _github_json(
        repo_path,
        "pr",
        "list",
        "--head",
        branch,
        "--state",
        "open",
        "--limit",
        "1",
        "--json",
        "number,title,state,isDraft,url,statusCheckRollup",
    )
    payload = {
        "repo": repo_name,
        "configured": True,
        "branch": branch,
        "repository": repository,
        "pull_request": prs[0] if isinstance(prs, list) and prs else None,
        "runs": runs if isinstance(runs, list) else [],
        "runs_available": isinstance(runs, list),
    }
    if not payload["runs_available"]:
        payload["error_code"] = runs_error or "unknown"
    return payload


def _repo_file_count(repo_path: Path, limit: int = 500) -> int:
    count = 0
    for path in repo_path.rglob("*"):
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in ALLOWED_EXTENSIONS:
            count += 1
            if count >= limit:
                return count
    return count


def _repo_path(repo_name: str) -> Path:
    root = settings.udos_root.expanduser().resolve()
    if not repo_name or repo_name.startswith(".") or Path(repo_name).name != repo_name:
        raise ValueError("Repository must be a direct child of the code workspace")
    repo_path = (root / repo_name).resolve()
    if repo_path.parent != root or (root / repo_name).is_symlink():
        raise ValueError("Repository escapes the code workspace")
    if not repo_path.exists() or not repo_path.is_dir():
        raise FileNotFoundError(repo_name)
    return repo_path


def _safe_file_path(repo_name: str, relative_path: str) -> Path:
    repo_path = _repo_path(repo_name)
    file_path = (repo_path / relative_path).resolve()
    if repo_path not in file_path.parents and file_path != repo_path:
        raise ValueError("Path escapes repository root")
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(relative_path)
    if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported file type")
    return file_path


def _safe_new_file_path(repo_name: str, relative_path: str) -> Path:
    repo_path = _repo_path(repo_name)
    file_path = (repo_path / relative_path).resolve()
    if repo_path not in file_path.parents or file_path == repo_path:
        raise ValueError("Path escapes repository root")
    if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported file type")
    return file_path


def _file_revision(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def _list_repos(scope: str = "code", exclude_system: bool = False) -> list[dict]:
    repos: list[dict] = []
    root = settings.udos_root.expanduser()
    if not root.exists():
        return repos

    seen: set[Path] = set()
    for child in sorted(root.iterdir(), key=lambda entry: entry.name.lower()):
        if child.is_symlink():
            # Aliases such as `uCode+` point at a real checkout. Only the
            # checkout itself is a repository, so one repository has one entry.
            continue
        if not child.is_dir() or not (child / ".git").exists():
            continue
        resolved = child.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)

        kind = _classify_repo(child)
        if exclude_system and kind in ("core", "system"):
            continue
        if scope == "code" and kind == "vault_or_docs":
            continue
        if scope == "vault" and kind != "vault_or_docs":
            continue
        if scope == "system" and kind not in ("core", "system"):
            continue

        branch = _git_output(child, "rev-parse", "--abbrev-ref", "HEAD") or "unknown"
        status_lines = _git_output(child, "status", "--porcelain").splitlines()
        remote = _git_output(child, "remote", "get-url", "origin") or "No remote"
        changes = len([line for line in status_lines if line.strip()])
        repos.append(
            {
                "id": child.name,
                "name": child.name,
                "path": str(child),
                "branch": branch,
                "status": "clean" if changes == 0 else "modified",
                "changes": changes,
                "remote": remote,
                "fileCount": _repo_file_count(child),
                "kind": kind,
            }
        )

    return repos


def _list_repo_files(
    repo_name: str,
    limit: int = 250,
    include_hidden: bool = False,
    include_all_extensions: bool = False,
) -> list[dict]:
    repo_path = _repo_path(repo_name)

    files: list[dict] = []
    for path in repo_path.rglob("*"):
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        rel_path = path.relative_to(repo_path)
        if not include_hidden and any(part.startswith(".") for part in rel_path.parts):
            continue
        if not path.is_file():
            continue
        if not include_all_extensions and path.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue

        stat = path.stat()
        files.append(
            {
                "id": len(files) + 1,
                "name": str(rel_path),
                "type": path.suffix.lstrip(".").lower() or "file",
                "size": stat.st_size,
                "updatedAt": path.stat().st_mtime,
                "tags": [path.suffix.lstrip(".").lower()] if path.suffix else [],
                "binder": repo_name,
            }
        )
        if len(files) >= limit:
            break

    files.sort(key=lambda item: item["updatedAt"], reverse=True)
    for file in files:
        file["updatedAt"] = (
            __import__("datetime").datetime.fromtimestamp(file["updatedAt"]).isoformat()
        )
    return files


def _search_repo(repo_name: str, query: str, limit: int = 50) -> list[dict[str, Any]]:
    """Search bounded text files through ripgrep without invoking a shell."""
    repo_path = _repo_path(repo_name)
    term = query.strip()
    if not term or len(term) > 500:
        raise ValueError("query must contain between 1 and 500 characters")
    bounded_limit = max(1, min(limit, MAX_SEARCH_RESULTS))
    command = [
        "rg",
        "--line-number",
        "--column",
        "--no-heading",
        "--color",
        "never",
        "--fixed-strings",
        "--max-count",
        str(bounded_limit),
        "--",
        term,
        ".",
    ]
    try:
        result = subprocess.run(
            command, cwd=repo_path, capture_output=True, text=True, timeout=8, check=False
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Repository search is unavailable") from exc
    if result.returncode not in {0, 1}:
        raise RuntimeError((result.stderr or "Repository search failed")[:500])
    matches: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        parts = line.split(":", 3)
        if len(parts) != 4:
            continue
        path, line_number, column, preview = parts
        matches.append(
            {
                "path": path.removeprefix("./"),
                "line": int(line_number),
                "column": int(column),
                "preview": preview[:500],
            }
        )
        if len(matches) >= bounded_limit:
            break
    return matches


def _status_label(code: str) -> str:
    code = code.strip()
    if code in {"A", "??"}:
        return "added"
    if code == "D":
        return "deleted"
    return "modified"


def _review_summary(code: str, path: str) -> str:
    if code == "??":
        return f"Untracked file ready to stage: {path}"
    if "R" in code:
        return f"Renamed in working tree: {path}"
    if "D" in code:
        return f"Deleted from working tree: {path}"
    if "A" in code:
        return f"Added in working tree: {path}"
    return f"Modified in working tree: {path}"


def _list_repo_status(repo_name: str) -> dict[str, list[dict[str, Any]]]:
    """Return staged/unstaged status parsed from git porcelain output."""
    repo_path = _repo_path(repo_name)
    status_output = _git_output(repo_path, "status", "--porcelain")

    staged: list[dict[str, Any]] = []
    unstaged: list[dict[str, Any]] = []

    for raw in status_output.splitlines():
        if not raw.strip() or len(raw) < 3:
            continue

        x = raw[0]
        y = raw[1]
        path = raw[3:].lstrip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]

        if x not in {" ", "?"}:
            staged.append(
                {
                    "file": path,
                    "code": x,
                    "status": _status_label(x),
                }
            )

        if y not in {" "}:
            unstaged.append(
                {
                    "file": path,
                    "code": y,
                    "status": _status_label(y),
                }
            )

        if x == "?":
            unstaged.append(
                {
                    "file": path,
                    "code": "??",
                    "status": "added",
                }
            )

    return {"staged": staged, "unstaged": unstaged}


def _list_repo_review(repo_name: str) -> list[dict[str, Any]]:
    repo_path = _repo_path(repo_name)
    status_output = _git_output(repo_path, "status", "--porcelain")
    numstat_output = _git_output(repo_path, "diff", "--numstat")

    line_counts: dict[str, int] = {}
    for line in numstat_output.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_raw, deleted_raw, file_path = parts
        try:
            added = 0 if added_raw == "-" else int(added_raw)
            deleted = 0 if deleted_raw == "-" else int(deleted_raw)
        except ValueError:
            added = 0
            deleted = 0
        line_counts[file_path] = added + deleted

    reviews: list[dict[str, Any]] = []
    for raw in status_output.splitlines():
        if not raw.strip():
            continue
        code = raw[:2]
        path = raw[2:].lstrip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        status = _status_label(code)
        reviews.append(
            {
                "file": path,
                "status": status,
                "lines": line_counts.get(path, 0),
                "summary": _review_summary(code, path),
            }
        )

    return reviews


def _get_repo_file_preview(repo_name: str, relative_path: str) -> dict[str, Any]:
    file_path = _safe_file_path(repo_name, relative_path)
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    truncated = False
    if len(raw.encode("utf-8")) > MAX_PREVIEW_BYTES:
        raw = raw[:MAX_PREVIEW_BYTES]
        truncated = True
    stat = file_path.stat()
    return {
        "repo": repo_name,
        "path": relative_path,
        "content": raw,
        "type": file_path.suffix.lstrip(".").lower() or "file",
        "size": stat.st_size,
        "truncated": truncated,
        "updatedAt": __import__("datetime").datetime.fromtimestamp(stat.st_mtime).isoformat(),
        "revision": _file_revision(file_path),
    }


def _build_untracked_diff(repo_name: str, relative_path: str) -> str:
    preview = _get_repo_file_preview(repo_name, relative_path)
    header = [
        f"diff --git a/{relative_path} b/{relative_path}",
        "new file mode 100644",
        "index 0000000..0000000",
        "--- /dev/null",
        f"+++ b/{relative_path}",
        "@@ -0,0 +1 @@",
    ]
    body = [f"+{line}" for line in preview["content"].splitlines()]
    if not body:
        body = ["+"]
    return "\n".join(header + body)


def _get_repo_file_diff(repo_name: str, relative_path: str) -> dict[str, Any]:
    repo_path = _repo_path(repo_name)
    _safe_file_path(repo_name, relative_path)
    status_output = _git_output(repo_path, "status", "--porcelain", "--", relative_path)
    status_code = status_output[:2] if status_output else "  "

    if status_code == "??":
        diff_text = _build_untracked_diff(repo_name, relative_path)
        baseline = ""
        status = "added"
    else:
        diff_text = _git_output(repo_path, "diff", "--", relative_path)
        if not diff_text:
            diff_text = _git_output(repo_path, "diff", "--cached", "--", relative_path)
        if status_code[1] != " ":
            baseline = _git_output(repo_path, "show", f":{relative_path}")
        else:
            baseline = _git_output(repo_path, "show", f"HEAD:{relative_path}")
        status = _status_label(status_code.strip()) if status_code.strip() else "clean"

    return {
        "repo": repo_name,
        "path": relative_path,
        "status": status,
        "diff": diff_text,
        "hasDiff": bool(diff_text.strip()),
        "baseline": baseline,
    }


def _parse_repo_diff(diff_text: str, staged: bool) -> list[dict[str, Any]]:
    """Parse a git patch into files and independently applicable hunks."""
    lines = diff_text.splitlines()
    starts = [index for index, line in enumerate(lines) if line.startswith("diff --git ")]
    files: list[dict[str, Any]] = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        section = lines[start:end]
        first_hunk = next(
            (index for index, line in enumerate(section) if line.startswith("@@ ")),
            len(section),
        )
        header = section[:first_hunk]
        path = ""
        for line in header:
            if line.startswith("+++ b/"):
                path = line[6:]
                break
        if not path:
            marker = next((line for line in header if line.startswith("--- a/")), "")
            path = marker[6:] if marker else ""
        if not path:
            continue

        hunk_starts = [index for index, line in enumerate(section) if line.startswith("@@ ")]
        hunks: list[dict[str, Any]] = []
        for hunk_index, hunk_start in enumerate(hunk_starts):
            hunk_end = (
                hunk_starts[hunk_index + 1] if hunk_index + 1 < len(hunk_starts) else len(section)
            )
            hunk_lines = section[hunk_start:hunk_end]
            hunks.append(
                {
                    "index": hunk_index,
                    "header": hunk_lines[0],
                    "lines": hunk_lines[1:],
                    "patch": "\n".join([*header, *hunk_lines]) + "\n",
                }
            )
        section_text = "\n".join(section) + "\n"
        status = (
            "deleted"
            if any(line.startswith("deleted file mode ") for line in header)
            else "added"
            if any(line.startswith("new file mode ") for line in header)
            else "modified"
        )
        files.append(
            {
                "path": path,
                "status": status,
                "staged": staged,
                "fingerprint": hashlib.sha256(section_text.encode()).hexdigest(),
                "hunks": hunks,
            }
        )
    return files


def _get_repo_diffs(repo_name: str, staged: bool = False) -> dict[str, Any]:
    repo_path = _repo_path(repo_name)
    args = ["diff"]
    if staged:
        args.append("--cached")
    args.extend(["--no-ext-diff", "--unified=3"])
    diff_text = _git_output(repo_path, *args)
    return {"repo": repo_name, "staged": staged, "files": _parse_repo_diff(diff_text, staged)}


def _diagnose_repo_file(repo_name: str, relative_path: str) -> dict[str, Any]:
    file_path = _safe_file_path(repo_name, relative_path)
    text = file_path.read_text(encoding="utf-8", errors="replace")
    suffix = file_path.suffix.lower()
    adapter = {".py": "python-ast", ".json": "json", ".yaml": "yaml", ".yml": "yaml"}.get(suffix)
    if adapter is None:
        return {
            "repo": repo_name,
            "path": relative_path,
            "supported": False,
            "adapter": None,
            "diagnostics": [],
        }
    diagnostics: list[dict[str, Any]] = []
    try:
        if suffix == ".py":
            ast.parse(text, filename=relative_path)
        elif suffix == ".json":
            json.loads(text)
        else:
            import yaml

            yaml.safe_load(text)
    except (SyntaxError, json.JSONDecodeError) as exc:
        diagnostics.append(
            {
                "severity": "error",
                "line": getattr(exc, "lineno", 1) or 1,
                "column": getattr(exc, "offset", 1) or 1,
                "message": str(exc)[:500],
            }
        )
    except Exception as exc:
        diagnostics.append({"severity": "error", "line": 1, "column": 1, "message": str(exc)[:500]})
    return {
        "repo": repo_name,
        "path": relative_path,
        "supported": True,
        "adapter": adapter,
        "diagnostics": diagnostics,
    }


def _clean_inline(value: Any, limit: int = 220) -> str:
    """Normalize text for compact context lines in prompts/logs."""
    if not isinstance(value, str):
        return ""
    compact = " ".join(value.split())
    if len(compact) <= limit:
        return compact
    return f"{compact[: limit - 3]}..."


def _summarize_binder_context(
    context: dict[str, Any] | None,
    meta: dict[str, Any] | None = None,
) -> str:
    """Return a deterministic summary block for Binder context attachment."""
    if context is None:
        return ""

    repo_raw = context.get("repository")
    lane_raw = context.get("lane")
    focus_raw = context.get("focus")

    repo: dict[str, Any] = repo_raw if isinstance(repo_raw, dict) else {}
    lane: dict[str, Any] = lane_raw if isinstance(lane_raw, dict) else {}
    focus: dict[str, Any] = focus_raw if isinstance(focus_raw, dict) else {}

    version = _clean_inline(context.get("version"), 32)
    fingerprint = _clean_inline(context.get("fingerprint"), 80)
    repo_name = _clean_inline(repo.get("name"), 80)
    repo_branch = _clean_inline(repo.get("branch"), 80)
    lane_name = _clean_inline(lane.get("name"), 80)
    goal = _clean_inline(focus.get("goal"), 220)

    tasks_raw = focus.get("tasks")
    tasks: list[str] = []
    if isinstance(tasks_raw, list):
        tasks = [
            _clean_inline(item, 120) for item in tasks_raw if isinstance(item, str) and item.strip()
        ][:3]

    source_repo = ""
    source_path = ""
    if isinstance(meta, dict):
        source_repo = _clean_inline(meta.get("repo"), 80)
        source_path = _clean_inline(meta.get("path"), 120)

    lines = ["Binder context (compiled):"]
    if version:
        lines.append(f"- Version: {version}")
    if fingerprint:
        lines.append(f"- Fingerprint: {fingerprint}")
    if repo_name or repo_branch:
        lines.append(f"- Repository: {repo_name or 'unknown'} @ {repo_branch or 'unknown'}")
    if lane_name:
        lines.append(f"- Lane: {lane_name}")
    if goal:
        lines.append(f"- Goal: {goal}")
    if tasks:
        lines.append(f"- Top tasks: {' | '.join(tasks)}")
    if source_repo:
        lines.append(f"- Source: {source_repo}{(':' + source_path) if source_path else ''}")

    return "\n".join(lines)


def _announce_dev(status: str) -> None:
    """Broadcast the Developer extension online/offline state to the UI Hub.

    The Developer surface is now self-hosted within uCore — the uDev repo
    has been retired.  This announces the integrated developer capability.
    """
    try:
        from app.api.render_api import publish_event

        publish_event(
            "extension_online" if status == "online" else "extension_offline",
            {
                "id": "ucore-developer",
                "name": "Developer",
                "version": settings.version,
                "status": status,
            },
        )
    except Exception:
        # Best-effort; the frontend polls /api/developer/status as a fallback.
        pass


async def handle_developer_status(request: web.Request) -> web.Response:
    """Compatibility status; frontend availability does not imply a dev runtime."""
    return web.json_response({"active": False, "status": "retired", "owner": "external-development"})


async def handle_list_repos(request: web.Request) -> web.Response:
    """GET /api/developer/repos — list code repositories under ~/Code."""
    scope = request.query.get("scope", "code")
    exclude_system = _to_bool(
        request.query.get("exclude_system"),
        default=False,
    )
    try:
        repos = _list_repos(scope=scope, exclude_system=exclude_system)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)
    return web.json_response({"repos": repos, "count": len(repos)})


async def handle_repo_github_status(request: web.Request) -> web.Response:
    """GET /api/developer/repos/{repo_name}/github — PR and Actions state."""
    repo_name = request.match_info["repo_name"]
    try:
        branch_view = request.query.get("branch_view", "working")
        if branch_view not in {"default", "working"}:
            return web.json_response({"error": "Choose default or working branch."}, status=400)
        payload = _repo_github_status(repo_name, branch_view)
    except FileNotFoundError:
        return web.json_response(
            {"error": f"Repository not found: {repo_name}"},
            status=404,
        )
    return web.json_response(payload)


async def handle_list_repo_files(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    include_hidden = _to_bool(request.query.get("include_hidden"), default=False)
    include_all_extensions = _to_bool(
        request.query.get("include_all_extensions"),
        default=False,
    )
    try:
        limit = int(request.query.get("limit", "250"))
    except ValueError:
        return web.json_response({"error": "Invalid query param: limit"}, status=400)
    limit = max(1, min(limit, 20000))
    try:
        files = _list_repo_files(
            repo_name,
            limit=limit,
            include_hidden=include_hidden,
            include_all_extensions=include_all_extensions,
        )
    except FileNotFoundError:
        return web.json_response({"error": f"Repository not found: {repo_name}"}, status=404)
    return web.json_response(
        {
            "repo": repo_name,
            "files": files,
            "limit": limit,
            "include_hidden": include_hidden,
            "include_all_extensions": include_all_extensions,
        }
    )


async def handle_search_repo(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    query = request.query.get("q", "")
    try:
        limit = int(request.query.get("limit", "50"))
        matches = _search_repo(repo_name, query, limit)
    except FileNotFoundError:
        return web.json_response({"error": f"Repository not found: {repo_name}"}, status=404)
    except (RuntimeError, ValueError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(
        {"repo": repo_name, "query": query, "matches": matches, "count": len(matches)}
    )


async def handle_get_repo_file_preview(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    relative_path = request.query.get("path", "").strip()
    if not relative_path:
        return web.json_response({"error": "Missing required query param: path"}, status=400)
    try:
        payload = _get_repo_file_preview(repo_name, relative_path)
    except FileNotFoundError:
        return web.json_response({"error": f"File not found: {relative_path}"}, status=404)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(payload)


async def handle_diagnose_repo_file(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    relative_path = request.query.get("path", "").strip()
    try:
        payload = _diagnose_repo_file(repo_name, relative_path)
    except FileNotFoundError:
        return web.json_response({"error": f"File not found: {relative_path}"}, status=404)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(payload)


async def handle_get_repo_file_diff(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    relative_path = request.query.get("path", "").strip()
    if not relative_path:
        return web.json_response({"error": "Missing required query param: path"}, status=400)
    try:
        payload = _get_repo_file_diff(repo_name, relative_path)
    except FileNotFoundError:
        return web.json_response({"error": f"File not found: {relative_path}"}, status=404)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(payload)


async def handle_get_repo_diffs(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    try:
        payload = _get_repo_diffs(repo_name, staged=_to_bool(request.query.get("staged")))
    except FileNotFoundError:
        return web.json_response({"error": f"Repository not found: {repo_name}"}, status=404)
    return web.json_response(payload)


async def handle_list_repo_review(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    try:
        review = _list_repo_review(repo_name)
    except FileNotFoundError:
        return web.json_response({"error": f"Repository not found: {repo_name}"}, status=404)
    return web.json_response({"repo": repo_name, "review": review})


async def handle_repo_status(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    try:
        status = _list_repo_status(repo_name)
    except FileNotFoundError:
        return web.json_response(
            {"error": f"Repository not found: {repo_name}"},
            status=404,
        )
    return web.json_response({"repo": repo_name, **status})


# ─── Governed ACP Developer operations (read-only) ────────────────


def _load_developer_conversation_archive() -> list[dict[str, Any]]:
    """Load historical Developer Chat records without restoring an executor."""
    path = settings.data_dir / "developer-conversations.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    records = []
    for record in payload:
        if not isinstance(record, dict) or not record.get("id"):
            continue
        archived = dict(record)
        if archived.get("status") in {"queued", "running"}:
            archived["status"] = "interrupted"
        records.append(archived)
    return records


async def handle_list_developer_conversations(request: web.Request) -> web.Response:
    conversations = [
        {
            "id": record.get("id"),
            "title": record.get("title", ""),
            "repository": record.get("repository", ""),
            "status": record.get("status", "archived"),
        }
        for record in reversed(_load_developer_conversation_archive())
    ]
    return web.json_response(
        {
            "conversations": conversations,
            "count": len(conversations),
            "read_only": True,
        }
    )


async def handle_get_developer_conversation(request: web.Request) -> web.Response:
    conversation_id = request.match_info["conversation_id"]
    record = next(
        (
            item
            for item in _load_developer_conversation_archive()
            if str(item.get("id")) == conversation_id
        ),
        None,
    )
    if record is None:
        return web.json_response({"error": "Conversation not found"}, status=404)
    return web.json_response({**record, "readOnly": True})


async def handle_developer_operation_capabilities(request: web.Request) -> web.Response:
    return web.json_response({"available": False, "status": "retired", "owner": "external-development", "actions": []})


async def handle_list_developer_operations(request: web.Request) -> web.Response:
    repository = request.query.get("repository", "").strip()
    operations = get_developer_operation_manager().list(repository)
    return web.json_response({"operations": operations, "count": len(operations)})


async def handle_get_developer_operation(request: web.Request) -> web.Response:
    try:
        operation = get_developer_operation_manager().get(request.match_info["operation_id"])
    except KeyError as exc:
        return web.json_response({"error": str(exc)}, status=404)
    return web.json_response(operation.public())


async def handle_cancel_developer_operation(request: web.Request) -> web.Response:
    try:
        operation = await get_developer_operation_manager().cancel(
            request.match_info["operation_id"]
        )
    except KeyError as exc:
        return web.json_response({"error": str(exc)}, status=404)
    return web.json_response(operation.public())


# ─── Bounded repository commands (read-only) ──────────────────────


async def handle_developer_command_actions(request: web.Request) -> web.Response:
    repo_name = request.match_info["repo_name"]
    try:
        actions = get_developer_command_manager().discover(repo_name, _repo_path(repo_name))
    except FileNotFoundError:
        return web.json_response({"error": f"Repository not found: {repo_name}"}, status=404)
    return web.json_response({"repo": repo_name, "actions": actions, "execution_available": False, "owner": "external-development"})


async def handle_list_developer_command_runs(request: web.Request) -> web.Response:
    repository = request.query.get("repository", "").strip()
    runs = get_developer_command_manager().list(repository)
    return web.json_response({"runs": runs, "count": len(runs), "audit": "developer-actions.jsonl"})


async def handle_get_developer_command_run(request: web.Request) -> web.Response:
    try:
        run = get_developer_command_manager().get(request.match_info["run_id"])
    except KeyError as exc:
        return web.json_response({"error": str(exc)}, status=404)
    return web.json_response(run.public())


async def handle_cancel_developer_command(request: web.Request) -> web.Response:
    try:
        run = await get_developer_command_manager().cancel(request.match_info["run_id"])
    except KeyError as exc:
        return web.json_response({"error": str(exc)}, status=404)
    return web.json_response(run.public())
