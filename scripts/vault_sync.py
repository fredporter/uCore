"""Vault history markers: write a sync commit that says when, and audit ones that don't.

Owner: uCore Engineering.

A private vault that holds identifiers is only as good as its history, and the history
had 16 byte-identical subjects: ``Auto-sync Wed Apr 22 21:39:02 AEST 2026`` — a frozen
date from an external script, repeated for every commit. From that log you cannot tell
when anything was captured.

This writes the marker instead:

    vault sync 2026-12-01T14:33:07Z (+3 files)
    Sync-Id: 20261201T143307Z-9f2c1ab4

and audits existing history, because a marker nobody checks decays the same way.

    python3 scripts/vault_sync.py --repo ~/Documents/Vault                 # print the marker
    python3 scripts/vault_sync.py --repo ~/Documents/Vault --commit        # commit what is staged
    python3 scripts/vault_sync.py --repo ~/Documents/Vault --check         # audit recent history

Without ``--repo`` the personal vault resolves from settings-compatible
sources: ``UDOS_VAULT_ROOT`` / ``UDOS_USER_VAULT_ROOT``, then
``$UDOS_HOME/data/vault_paths.json``, then ``~/Documents/Vault``
(see ``scripts/vault_roots.py``). An explicit ``--repo`` always wins.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from vault_roots import personal_vault_root
except ImportError:  # spec-loaded by the backend tests under another name
    from scripts.vault_roots import personal_vault_root

#: How far back the audit looks. A vault syncs often; old history is history.
AUDIT_DEPTH = 40


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def staged_paths(repo: Path) -> list[str]:
    out = git(repo, "diff", "--cached", "--name-only")
    return [line for line in out.splitlines() if line.strip()]


def marker(repo: Path, when: datetime | None = None) -> tuple[str, str]:
    """Return (commit message, sync id) for the currently staged set."""
    when = when or datetime.now(UTC)
    paths = sorted(staged_paths(repo))
    stamp = when.strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256(
        (stamp + "\n" + "\n".join(paths)).encode("utf-8")
    ).hexdigest()[:8]
    sync_id = f"{stamp}-{digest}"
    count = len(paths)
    subject = f"vault sync {when.strftime('%Y-%m-%dT%H:%M:%SZ')} (+{count} file{'s' if count != 1 else ''})"
    body = f"Sync-Id: {sync_id}"
    if paths:
        shown = paths[:20]
        body += "\n\n" + "\n".join(f"- {path}" for path in shown)
        if count > len(shown):
            body += f"\n- … and {count - len(shown)} more"
    return f"{subject}\n\n{body}\n", sync_id


def audit(repo: Path, depth: int = AUDIT_DEPTH) -> dict:
    """Report commits whose markers cannot be trusted."""
    raw = git(repo, "log", f"-{depth}", "--format=%H%x00%cI%x00%s")
    commits = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        sha, committed, subject = line.split("\x00", 2)
        commits.append({"sha": sha, "committed": committed, "subject": subject})

    subjects: dict[str, list[str]] = {}
    for commit in commits:
        subjects.setdefault(commit["subject"], []).append(commit["sha"])

    duplicates = [
        {"subject": subject, "count": len(shas), "examples": shas[:3]}
        for subject, shas in subjects.items()
        if len(shas) > 1
    ]
    unmarked = [
        commit["sha"] for commit in commits
        if commit["subject"].startswith(("Auto-sync", "auto-sync"))
    ]
    return {
        "commits": len(commits),
        "duplicate_subjects": duplicates,
        "unmarked_sync_commits": unmarked,
        "ok": not duplicates and not unmarked,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help=(
            "Vault repository (default: UDOS_VAULT_ROOT/UDOS_USER_VAULT_ROOT, "
            "then $UDOS_HOME/data/vault_paths.json, then ~/Documents/Vault)"
        ),
    )
    parser.add_argument("--commit", action="store_true", help="Commit the staged set.")
    parser.add_argument("--check", action="store_true", help="Audit recent history.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo = personal_vault_root(args.repo)
    if not (repo / ".git").exists():
        print(f"{repo} is not a git repository", file=sys.stderr)
        return 1

    if args.check:
        report = audit(repo)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"{report['commits']} commit(s) audited")
            for item in report["duplicate_subjects"]:
                print(f"  duplicate marker ×{item['count']}: {item['subject']}")
            if report["unmarked_sync_commits"]:
                print(f"  {len(report['unmarked_sync_commits'])} unmarked sync commit(s)")
            print("  history markers OK" if report["ok"] else "  history markers DEFECTIVE")
        return 0 if report["ok"] else 1

    if args.commit:
        if not staged_paths(repo):
            print("nothing staged; nothing to sync", file=sys.stderr)
            return 1
        message, sync_id = marker(repo)
        git(repo, "commit", "-m", message)
        print(f"committed sync {sync_id}")
        return 0

    message, sync_id = marker(repo)
    print(message if not args.json else json.dumps({"sync_id": sync_id, "message": message}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
