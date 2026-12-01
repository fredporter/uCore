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
import threading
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
_LIFECYCLE_LOCK = threading.Lock()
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


def _wait_http(
    url: str, timeout: int = READY_TIMEOUT_SECONDS, *, process: subprocess.Popen | None = None
) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 500:
                    return True
        except urllib.error.HTTPError as exc:
            # A 404 still proves the process is serving; only 5xx means not yet.
            if exc.code < 500:
                return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.5)
    return False


def pick_dist(worktree: Path | None, repo: Path) -> tuple[Path, str]:
    """Deprecated shim: uCore-shaped builds only. Use resolve_frontend."""
    if worktree is not None:
        built = worktree / "frontend-vue" / "dist" / "index.html"
        if built.is_file():
            return built.parent, "worktree-build"
    shared = repo / "frontend-vue" / "dist" / "index.html"
    if shared.is_file():
        return shared.parent, "shared-build"
    raise PreviewError("no built frontend found (worktree or shared dist)")


FRONTEND_DIRS = ("frontend-vue", "groovebox-vue", "frontend", "web", "ui", "app/web")
STATIC_OUTPUTS = (
    "frontend-vue/dist",
    "dist",
    "build",
    "app/static",
    "frontend/dist",
    "web/dist",
)
BUILD_TIMEOUT_SECONDS = 240
# The launchd service inherits a minimal PATH, so Homebrew pythons are named
# explicitly rather than hoped for through ``which``.
HOST_PYTHONS = ("/opt/homebrew/bin/python3", "/usr/local/bin/python3")


def _vite_app(root: Path) -> Path | None:
    for name in FRONTEND_DIRS:
        candidate = root / name
        if not (candidate / "index.html").is_file():
            continue
        if any(candidate.glob("vite.config.*")):
            return candidate
    return None


def _static_output(root: Path) -> Path | None:
    for name in STATIC_OUTPUTS:
        candidate = root / name
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _shell_surface(root: Path) -> Path | None:
    """A repository-root app shell (``shell/index.html``) is served from the root.

    The shell keeps its own relative paths to ``packages/`` and ``library/``, so
    the repository root is the document root and ``shell/index.html`` the entry
    document.
    """
    for name in ("shell", "app-shell"):
        if (root / name / "index.html").is_file():
            return root
    return None


def _demo_page(root: Path) -> tuple[Path, str] | None:
    """A bundle demo page (``demo/index.html`` loading ``../dist``) is a surface."""
    pages = sorted(
        path
        for path in list(root.glob("*/demo/index.html")) + list(root.glob("*/*/demo/index.html"))
        if "node_modules" not in path.parts
    )
    if not pages:
        return None
    page = pages[0]
    return page.parent.parent, f"{page.parent.name}/index.html"


def build_frontend(source: Path, out: Path) -> None:
    """Build the card's own Vite app into the preview runtime, never into the repo."""
    npx = shutil.which("npx")
    if not npx:
        raise PreviewError("npx not found; install the engineering Node toolchain")
    out.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [npx, "vite", "build", "--outDir", str(out), "--emptyOutDir"],
            cwd=str(source),
            capture_output=True,
            text=True,
            timeout=BUILD_TIMEOUT_SECONDS,
            env={**os.environ, "CI": "1"},
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PreviewError(f"frontend build could not run: {exc}") from exc
    if result.returncode != 0 or not (out / "index.html").is_file():
        detail = (result.stderr or result.stdout or "").strip()[-400:]
        raise PreviewError(f"frontend build failed: {detail}")


def resolve_frontend(worktree: Path | None, repo: Path, root: Path) -> dict[str, Any]:
    """Find the surface to serve: the card's Vite app, its build, or a demo page."""
    for where, base, label in (
        ("worktree", worktree, "worktree"),
        ("repo", repo, "repo"),
    ):
        if base is None:
            continue
        app = _vite_app(base)
        if app is not None:
            out = root / "dist"
            build_frontend(app, out)
            return {
                "dist": out,
                "index": "index.html",
                "strategy": f"{label}-build",
                "warning": (
                    f"built {app.name} from the {where} into the preview runtime; "
                    "uncommitted frontend edits are included"
                ),
            }
        static = _static_output(base)
        if static is not None:
            return {
                "dist": static,
                "index": "index.html",
                "strategy": f"{label}-static",
                "warning": (
                    f"serves the {where}'s existing build at {static.name}; "
                    "rebuild it to see frontend edits"
                ),
            }

        shell = _shell_surface(base)
        if shell is not None:
            return {
                "dist": shell,
                "index": "shell/index.html",
                "strategy": f"{label}-shell",
                "warning": (
                    "serves the repository app shell from the repository root; "
                    "dotfiles and node_modules are not reachable"
                ),
            }

    demo = _demo_page(worktree or repo)
    if demo is not None:
        dist, index = demo
        return {
            "dist": dist,
            "index": index,
            "strategy": "demo-static",
            "warning": (
                "bundle demo page only: this repository has no app shell, "
                "so the preview shows its demo surface"
            ),
        }

    raise PreviewError(
        "no web surface in this repository (no Vite app, built index.html or demo page)"
    )


def pick_python(base: Path, need: str | None = None) -> str:
    """Choose an interpreter that can run this repository's backend.

    A card repository may carry its own ``.venv``; a FastAPI app may need a
    framework the host uCore venv does not have. ``need`` names a module the
    interpreter must be able to import.
    """
    candidates: list[Path] = [
        base / ".venv" / "bin" / "python",
        base / ".venv" / "bin" / "python3",
        base / "venv" / "bin" / "python",
        Path(sys.executable),
    ]
    system = shutil.which("python3")
    if system:
        candidates.append(Path(system))
    candidates.extend(Path(path) for path in HOST_PYTHONS)

    seen: set[str] = set()
    for candidate in candidates:
        if str(candidate) in seen:
            continue
        seen.add(str(candidate))
        if not candidate.is_file():
            continue
        if need is None:
            return str(candidate)
        try:
            check = subprocess.run(
                [str(candidate), "-c", f"import {need}"],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if check.returncode == 0:
            return str(candidate)
    raise PreviewError(f"no Python interpreter on this host can import {need}")


def resolve_backend(base: Path) -> dict[str, Any] | None:
    """Find how to run the card's own web backend, or None for a static preview."""
    for module_root, cwd in (("backend/app", "backend"), ("app", ".")):
        package = base / module_root
        if (package / "__main__.py").is_file():
            directory = base / cwd
            return {
                "kind": "module",
                "cwd": directory,
                "pythonpath": directory,
                "args": ["-m", "app"],
                "health": "/api/health",
            }

    for relative, module in (("app/main.py", "app.main:app"), ("backend/main.py", "main:app")):
        entry = base / relative
        if not entry.is_file():
            continue
        try:
            text = entry.read_text(errors="ignore")
        except OSError:
            continue
        if "FastAPI(" in text:
            directory = base / "backend" if relative.startswith("backend/") else base
            return {
                "kind": "uvicorn",
                "cwd": directory,
                "pythonpath": directory,
                "args": ["-m", "uvicorn", module, "--host", "127.0.0.1"],
                "health": "/",
            }
    return None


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


def _running(entry: dict[str, Any]) -> bool:
    if not _alive(entry.get("preview_pid", 0)):
        return False
    return not entry.get("backend_kind") or _alive(entry.get("backend_pid", 0))


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "card": entry["card"],
        "url": entry["url"],
        "status": "running" if _running(entry) else "stopped",
        "strategy": entry.get("strategy"),
        "dist": entry.get("dist"),
        "index": entry.get("index", "index.html"),
        "static_only": entry.get("static_only", False),
        "backend_kind": entry.get("backend_kind"),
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
    """Serialize port selection, build, process launch and registry publication."""
    if not _LIFECYCLE_LOCK.acquire(timeout=3):
        raise PreviewError("A preview is already starting or stopping. Wait for it to finish and try again.")
    try:
        return _start_preview(card, repo, worktree)
    finally:
        _LIFECYCLE_LOCK.release()


def _start_preview(card: str, repo: Path, worktree: Path | None) -> dict[str, Any]:
    if not CARD_RE.match(card or ""):
        raise PreviewError("invalid card id")
    data = _load()
    existing = data["items"].get(card)
    if existing and _running(existing):
        return _public(existing)
    if existing:
        _stop_preview(card)
        data = _load()

    taken = {
        port
        for item in data["items"].values()
        for port in (item.get("backend_port"), item.get("preview_port"))
        if port
    }
    preview_port = _allocate(PREVIEW_PORTS, taken)

    repo = Path(repo).resolve()
    worktree = Path(worktree).resolve() if worktree else None
    base = worktree or repo
    root = _preview_root(card)
    for name in ("udos", "Vault", "Shared", "Public"):
        (root / name).mkdir(parents=True, exist_ok=True)
    seeded = _seed_state(root)
    for name in ("backend.log", "preview.log"):
        (root / name).unlink(missing_ok=True)

    frontend = resolve_frontend(worktree, repo, root)
    backend_spec = resolve_backend(base)

    env = {
        **os.environ,
        "PYTHONPATH": str(backend_spec["pythonpath"] if backend_spec else base),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "UDOS_HOME": str(root / "udos"),
        "UCORE_HOST": "127.0.0.1",
        "UCORE_AUTO_START": "0",
        "UCORE_DATA_DIR": str(root / "udos" / "data"),
        "UCORE_CONFIG_DIR": str(root / "udos" / "config"),
        "UCORE_LOGS_DIR": str(root / "udos" / "logs"),
        "UCORE_MEMORY_DIR": str(root / "udos" / "memory"),
        "UCORE_SECRETS_DIR": str(root / "udos" / "secrets"),
        "UDOS_VAULT_ROOT": str(root / "Vault"),
        "UDOS_SHARED_ROOT": str(root / "Shared"),
        "UDOS_PUBLIC_ROOT": str(root / "Public"),
    }

    warning = frontend["warning"]
    backend = None
    backend_port = None
    preview = None
    try:
        if backend_spec is not None:
            backend_port = _allocate(BACKEND_PORTS, taken)
            python = pick_python(
                base, "uvicorn" if backend_spec["kind"] == "uvicorn" else None
            )
            backend = _spawn(
                [python, *backend_spec["args"], "--port", str(backend_port)],
                backend_spec["cwd"],
                env,
                root / "backend.log",
            )
            health = f"http://127.0.0.1:{backend_port}{backend_spec['health']}"
            if not _wait_http(health, process=backend):
                raise PreviewError(
                    f"card backend did not become ready; see {root / 'backend.log'}"
                )
        else:
            warning = "; ".join(
                part
                for part in (warning, "no card backend, so /api answers 404 in this preview")
                if part
            )

        args = [
            sys.executable,
            str(preview_script()),
            "--port",
            str(preview_port),
            "--dist",
            str(frontend["dist"]),
            "--index",
            frontend["index"],
        ]
        if backend_port is not None:
            args += ["--api", f"http://127.0.0.1:{backend_port}"]
        preview = _spawn(args, repo, env, root / "preview.log")
        if not _wait_http(f"http://127.0.0.1:{preview_port}/", process=preview):
            raise PreviewError(f"preview host did not become ready; see {root / 'preview.log'}")
    except Exception:
        if backend is not None:
            _stop_pid(backend.pid, f"--port {backend_port}", "backend")
        if preview is not None:
            _stop_pid(preview.pid, f"preview_server.py --port {preview_port}", "preview")
        raise

    entry = {
        "card": card,
        "repo": str(repo),
        "worktree": str(worktree) if worktree else None,
        "dist": str(frontend["dist"]),
        "index": frontend["index"],
        "strategy": frontend["strategy"],
        "static_only": backend_spec is None,
        "backend_kind": backend_spec["kind"] if backend_spec else None,
        "backend_port": backend_port,
        "preview_port": preview_port,
        "backend_pid": backend.pid if backend is not None else None,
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
    if not _LIFECYCLE_LOCK.acquire(timeout=3):
        raise PreviewError("A preview is already starting or stopping. Wait for it to finish and try again.")
    try:
        return _stop_preview(card)
    finally:
        _LIFECYCLE_LOCK.release()


def _stop_preview(card: str) -> dict[str, Any]:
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
        f"--port {entry.get('backend_port')}",
        "backend",
    )
    _save(data)
    return {"card": card, "status": "stopped"}

