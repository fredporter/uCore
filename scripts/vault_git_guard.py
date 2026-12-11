"""Install and verify the private Vault repository guards.

Owner: uCore Engineering tooling. Lifecycle: one-shot ``--install`` after a Vault
clone or repair, plus ``--check`` in maintenance. The Vault is the single personal
vault (Layer 2) and its repository is **private and text-only**: markdown, JSON and
similar stay in git; attachments, mail archives and binaries never do.

``--install`` writes three things under ``<vault>/.git``:

* ``hooks/pre-commit`` — refuses non-text files, anything over 1 MiB, and secrets.
* ``hooks/pre-push`` — refuses every remote except the allowlist in
  ``.git/allowed-remotes``, which defaults to the one private origin.
* ``allowed-remotes`` — the explicit egress list.

``--check`` reports the directory mode (must be 0700), tracked non-text files,
oversized blobs, secret patterns and any remote outside the allowlist.
"""
from __future__ import annotations

import argparse
import re
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from vault_roots import personal_vault_root
except ImportError:  # ``from scripts import vault_git_guard`` (backend tests)
    from scripts.vault_roots import personal_vault_root

TEXT_SUFFIXES = {
    ".md", ".markdown", ".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".txt",
    ".log", ".csv", ".tsv", ".canvas", ".html", ".htm", ".css", ".xml", ".toml",
    ".ini", ".ucode",
}
TEXT_NAMES = {".gitignore", ".gitattributes"}
MAX_BYTES = 1024 * 1024
SECRET_PATTERNS = (
    r"ghp_[A-Za-z0-9]{20,}",
    r"gho_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"sk-[A-Za-z0-9]{20,}",
    r"xox[baprs]-[A-Za-z0-9-]{10,}",
    r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
)
DEFAULT_REMOTES = (
    "git@github.com:fredporter/vault.git",
    "https://github.com/fredporter/vault.git",
)
GITIGNORE = """\
.DS_Store
*.tmp
.trash/
.obsidian/workspace.json
.obsidian/workspace-mobile.json
.obsidian/cache/
# text-only repository: binaries and archives live in the cloud spool, not in git
*.pdf
*.zip
*.tar
*.tar.gz
*.tgz
*.gz
*.7z
*.dmg
*.pkg
*.png
*.jpg
*.jpeg
*.gif
*.heic
*.tiff
*.webp
*.mp3
*.mp4
*.mov
*.wav
*.xlsx
*.xls
*.docx
*.doc
*.pptx
*.ppt
*.numbers
*.pages
*.key
*.eml
*.msg
*.tomb
"""
PRE_COMMIT = """#!/bin/bash
# Text-only, size-capped, secret-free commits. Paths are NUL-delimited so names
# with spaces survive.
set -uo pipefail
status=0
while IFS= read -r -d '' path; do
  case "$path" in
    *.md|*.markdown|*.json|*.jsonl|*.ndjson|*.yaml|*.yml|*.txt|*.log|*.csv|*.tsv|*.canvas|*.html|*.htm|*.css|*.xml|*.toml|*.ini|*.ucode|.gitignore|.gitattributes) ;;
    *) echo "vault: refusing non-text file: $path" >&2; status=1; continue ;;
  esac
  size=$(git cat-file -s ":$path" 2>/dev/null || echo 0)
  if [ "$size" -gt 1048576 ]; then
    echo "vault: refusing file over 1 MiB: $path ($size bytes)" >&2
    status=1
  fi
done < <(git diff --cached --name-only -z --diff-filter=ACM)
if [ "$status" -ne 0 ]; then
  echo "vault: move attachments to the cloud spool and keep only the manifest here." >&2
  exit 1
fi
while IFS= read -r -d '' path; do
  if git show ":$path" | grep -Eq 'ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----'; then
    echo "vault: secret pattern in $path — commit refused" >&2
    exit 1
  fi
done < <(git diff --cached --name-only -z --diff-filter=ACM)
exit 0
"""
PRE_PUSH = """#!/bin/sh
# Deny-by-default egress: only allowlisted remotes may receive this repository.
set -e
allow="$(git rev-parse --git-dir)/allowed-remotes"
url=$(git remote get-url "$1" 2>/dev/null || echo "")
if [ -z "$url" ]; then
  echo "vault: unknown remote '$1' — push refused" >&2
  exit 1
fi
if [ ! -f "$allow" ] || ! grep -Fxq "$url" "$allow"; then
  echo "vault: '$url' is not in .git/allowed-remotes — push refused" >&2
  exit 1
fi
exit 0
"""


def _vault(path: str | None) -> Path:
    """Resolve the personal vault from settings-compatible sources.

    Precedence: explicit ``--vault`` > ``UDOS_VAULT_ROOT`` /
    ``UDOS_USER_VAULT_ROOT`` > ``$UDOS_HOME/data/vault_paths.json`` >
    ``~/Documents/Vault`` (see ``scripts/vault_roots.py``).
    """
    return personal_vault_root(path)


def _write_executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def install(vault: Path) -> dict:
    if not (vault / ".git").is_dir():
        raise SystemExit(f"not a git repository: {vault}")
    hooks = vault / ".git" / "hooks"
    _write_executable(hooks / "pre-commit", PRE_COMMIT)
    _write_executable(hooks / "pre-push", PRE_PUSH)
    allow = vault / ".git" / "allowed-remotes"
    if not allow.exists():
        allow.write_text("\n".join(DEFAULT_REMOTES) + "\n", encoding="utf-8")
    ignore = vault / ".gitignore"
    existing = ignore.read_text(encoding="utf-8").splitlines() if ignore.exists() else []
    wanted = [line for line in GITIGNORE.splitlines() if line.strip()]
    missing = [line for line in wanted if line not in existing]
    if missing:
        merged = existing + ([] if not existing or existing[-1] == "" else [""]) + missing
        ignore.write_text("\n".join(merged) + "\n", encoding="utf-8")
    return {
        "vault": str(vault),
        "hooks": [str(hooks / "pre-commit"), str(hooks / "pre-push")],
        "allowed_remotes": str(allow),
        "gitignore": str(ignore),
        "gitignore_added": len(missing),
    }


def _tracked(vault: Path) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(vault), "ls-files"],
        capture_output=True, text=True, check=False,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def check(vault: Path) -> dict:
    problems: list[dict] = []
    mode = stat.S_IMODE(vault.stat().st_mode)
    if mode != 0o700:
        problems.append({"check": "mode", "detail": f"{oct(mode)} should be 0o700"})

    tracked = _tracked(vault)
    for name in tracked:
        path_name = Path(name)
        if path_name.suffix.lower() not in TEXT_SUFFIXES and path_name.name not in TEXT_NAMES:
            problems.append({"check": "non-text tracked file", "file": name})
            continue
        path = vault / name
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size > MAX_BYTES:
            problems.append({"check": "oversized tracked file", "file": name, "bytes": size})
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in SECRET_PATTERNS:
            if re.search(pattern, text):
                problems.append({"check": "secret pattern", "file": name, "pattern": pattern})
                break

    allow = vault / ".git" / "allowed-remotes"
    allowed = {
        line.strip()
        for line in allow.read_text(encoding="utf-8").splitlines()
        if line.strip()
    } if allow.exists() else set()
    remotes = subprocess.run(
        ["git", "-C", str(vault), "remote", "-v"],
        capture_output=True, text=True, check=False,
    ).stdout.splitlines()
    urls = {line.split()[1] for line in remotes if len(line.split()) >= 2}
    for url in sorted(urls):
        if url not in allowed:
            problems.append({"check": "remote not allowlisted", "url": url})

    return {
        "vault": str(vault),
        "mode": oct(mode),
        "tracked_files": len(tracked),
        "remotes": sorted(urls),
        "allowed_remotes": sorted(allowed),
        "problems": problems,
    }


def main() -> int:
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Write hooks, allowlist and .gitignore.")
    parser.add_argument("--check", action="store_true", help="Verify mode, tracked files, secrets and remotes.")
    parser.add_argument("--vault", default=None, help="Vault path (default: UDOS_VAULT_ROOT/UDOS_USER_VAULT_ROOT, then $UDOS_HOME/data/vault_paths.json, then ~/Documents/Vault).")
    args = parser.parse_args()
    vault = _vault(args.vault)

    if args.install:
        print(json.dumps(install(vault), indent=2))
        return 0
    report = check(vault)
    print(json.dumps(report, indent=2))
    return 0 if not report["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
