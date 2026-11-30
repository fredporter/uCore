"""Preview registry — one disposable preview per card, started on demand.

Owner: uCore Engineering tooling. Lifecycle: started and stopped by the
Approvals surface (A2); a supervisor prune follows later. Writes only under
``$UDOS_HOME/runtime/previews/<card>/`` and its registry file; it never writes
to a repository.

A preview is two loopback processes:

1. the card backend      ``python -m app --port <backend port>``
2. a static+proxy host   ``scripts/preview_server.py --port <preview port>``

The app shell then talks to the card's own code on one origin. ``PYTHONPATH``
and ``UDOS_*`` point at the card worktree and a disposable root.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger("ucore.previews")

SCHEMA = "ucore.previews.registry/1"
PREVIEW_PORTS = range(5300, 5400)
BACKEND_PORTS = range(5400, 5500)
READY_TIMEOUT_SECONDS = 25
CARD_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class PreviewError(RuntimeError):
    """A preview could not be started or stopped safely."""


def registry_path() -> Path:
    return settings.udos_home / "runtime" / "previews" / "registry.json"


def _load() -> dict[str, Any]:
    path = registry_path()
    if not path.is_file():
        return {"schema": SCHEMA, "items": {}}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"schema": SCHEMA, "items": {}}
    data.setdefault("items", {})
    return data


def _save(data: dict[str, Any]) -> None:
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        json.dump(data, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.replace(handle.name, path)


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _allocate(ranges: range, taken: set[int]) -> int:
    for port in ranges:
        if port not in taken and _port_free(port):
            taken.add(port)
            return port
    raise PreviewError("no free port in the reserved preview range")


def _alive(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    return True


def _owns(pid: int, needle: str) -> bool:
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return needle in result.stdout


def _wait_http(url: str, timeout: int = READY_TIMEOUT_SECONDS) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 500:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.5)
    return False


def pick_dist(worktree: Path | None, repo: Path) -> tuple[Path, str]:
    """Prefer the card's own build; fall back to the shared build."""
    if worktree is not None:
        built = worktree / "frontend-vue" / "dist" / "index.html"
        if built.is_file():
            return built.parent, "worktree-build"
    shared = repo / "frontend-vue" / "dist" / "index.html"
    if shared.is_file():
        return shared.parent, "shared-build"
    raise PreviewError("no built frontend found (worktree or shared dist)")


def preview_script() -> Path:
    candidate = Path(__file__).resolve().parents[3] / "scripts" / "preview_server.py"
    if candidate.is_file():
        return candidate
    fallback = Path.home() / "Code" / "uCore" / "scripts" / "preview_server.py"
    if fallback.is_file():
        return fallback
    raise PreviewError("scripts/preview_server.py not found")


def _preview_root(card: str) -> Path:
    return settings.udos_home / "runtime" / "previews" / card


def _spawn(args, cwd, env, log_path):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = log_path.open("a", encoding="utf-8")
    try:
        return subprocess.Popen(
            args,
            cwd=str(cwd),
            env=env,
            stdout=handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    finally:
        handle.close()


def _stop_pid(pid, needle, label):
    if not pid or not _alive(pid):
        return
    if not _owns(pid, needle):
        log.warning("%s pid %s does not match %r; leaving it alone", label, pid, needle)
        return
    try:
        os.kill(int(pid), signal.SIGTERM)
    except OSError:
        return
    for _ in range(20):
        if not _alive(pid):
            return
        time.sleep(0.25)
    try:
        os.kill(int(pid), signal.SIGKILL)
    except OSError:
        pass


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "card": entry["card"],
        "url": entry["url"],
        "status": "running" if _alive(entry.get("preview_pid", 0)) else "stopped",
        "strategy": entry.get("strategy"),
        "dist": entry.get("dist"),
        "backend_port": entry.get("backend_port"),
        "preview_port": entry.get("preview_port"),
        "started_at": entry.get("started_at"),
        "warning": entry.get("warning", ""),
    }


def status(card: str) -> dict[str, Any]:
    entry = _load()["items"].get(card)
    if not entry:
        return {"card": card, "status": "absent", "url": None}
    return _public(entry)


def list_previews() -> dict[str, Any]:
    """Every registered preview with its liveness, for the Approvals tab."""
    items = {card: _public(entry) for card, entry in _load()["items"].items()}
    return {"schema": SCHEMA, "count": len(items), "items": items}


def _seed_state(root: Path) -> list[str]:
    """Copy the small identity/settings state so the preview boots as this profile.

    Only ``data/`` (~1 MB) and ``identity/`` are copied, and only when the
    preview does not already hold them. The preview then writes its own copies,
    so live state is untouched.
    """
    seeded: list[str] = []
    for name in ("data", "identity"):
        source = settings.udos_home / name
        target = root / "udos" / name
        if source.is_dir() and not target.exists():
            try:
                shutil.copytree(source, target)
                seeded.append(name)
            except OSError as exc:
                log.warning("could not seed %s into the preview: %s", name, exc)
    return seeded


def start_preview(card: str, repo: Path, worktree: Path | None) -> dict[str, Any]:
    """Start (or reuse) one preview for a card. Idempotent while it is alive."""
    if not CARD_RE.match(card or ""):
        raise PreviewError("invalid card id")
    data = _load()
    existing = data["items"].get(card)
    if existing and _alive(existing.get("preview_pid", 0)):
        return _public(existing)
    if existing:
        stop_preview(card)
        data = _load()

    taken = {
        port
        for item in data["items"].values()
        for port in (item.get("backend_port"), item.get("preview_port"))
        if port
    }
    backend_port = _allocate(BACKEND_PORTS, taken)
    preview_port = _allocate(PREVIEW_PORTS, taken)

    repo = Path(repo).resolve()
    worktree = Path(worktree).resolve() if worktree else None
    root = _preview_root(card)
    for name in ("udos", "Vault", "Shared", "Public"):
        (root / name).mkdir(parents=True, exist_ok=True)
    seeded = _seed_state(root)

    backend_dir = (worktree or repo) / "backend"
    if not backend_dir.is_dir():
        raise PreviewError(f"no backend directory in {backend_dir}")

    env = {
        **os.environ,
        "PYTHONPATH": str(backend_dir),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "UDOS_HOME": str(root / "udos"),
        "UDOS_VAULT_ROOT": str(root / "Vault"),
        "UDOS_SHARED_ROOT": str(root / "Shared"),
        "UDOS_PUBLIC_ROOT": str(root / "Public"),
    }

    backend = _spawn(
        [sys.executable, "-m", "app", "--port", str(backend_port)],
        backend_dir,
        env,
        root / "backend.log",
    )
    preview = None
    try:
        if not _wait_http(f"http://127.0.0.1:{backend_port}/api/health"):
            raise PreviewError(f"card backend did not become ready; see {root / 'backend.log'}")
        dist, strategy = pick_dist(worktree, repo)
        warning = ""
        if strategy == "shared-build":
            warning = (
                "shared build: the current UI shell is served against the card's "
                "backend, so newer frontend routes can 404. Rebuild the card "
                "worktree's frontend for exact fidelity."
            )
        preview = _spawn(
            [
                sys.executable,
                str(preview_script()),
                "--port",
                str(preview_port),
                "--dist",
                str(dist),
                "--api",
                f"http://127.0.0.1:{backend_port}",
            ],
            repo,
            env,
            root / "preview.log",
        )
        if not _wait_http(f"http://127.0.0.1:{preview_port}/"):
            raise PreviewError(f"preview host did not become ready; see {root / 'preview.log'}")
    except Exception:
        _stop_pid(backend.pid, f"app --port {backend_port}", "backend")
        if preview is not None:
            _stop_pid(preview.pid, f"preview_server.py --port {preview_port}", "preview")
        raise

    entry = {
        "card": card,
        "repo": str(repo),
        "worktree": str(worktree) if worktree else None,
        "dist": str(dist),
        "strategy": strategy,
        "backend_port": backend_port,
        "preview_port": preview_port,
        "backend_pid": backend.pid,
        "preview_pid": preview.pid,
        "url": f"http://127.0.0.1:{preview_port}/",
        "started_at": datetime.now(tz=UTC).isoformat(),
        "seeded": seeded,
        "warning": warning,
    }
    data["items"][card] = entry
    _save(data)
    return _public(entry)


def stop_preview(card: str) -> dict[str, Any]:
    data = _load()
    entry = data["items"].pop(card, None)
    if not entry:
        return {"card": card, "status": "absent"}
    _stop_pid(
        entry.get("preview_pid", 0),
        f"preview_server.py --port {entry.get('preview_port')}",
        "preview",
    )
    _stop_pid(
        entry.get("backend_pid", 0),
        f"app --port {entry.get('backend_port')}",
        "backend",
    )
    _save(data)
    return {"card": card, "status": "stopped"}

