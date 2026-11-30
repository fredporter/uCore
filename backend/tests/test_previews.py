"""Preview registry: dist selection, idempotency, and safe stop."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import preview_registry as reg


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(reg.settings, "udos_home", tmp_path)
    return tmp_path


def test_pick_dist_prefers_the_worktree_build(tmp_path: Path) -> None:
    worktree = tmp_path / "wt"
    (worktree / "frontend-vue/dist").mkdir(parents=True)
    (worktree / "frontend-vue/dist/index.html").write_text("wt")
    repo = tmp_path / "repo"
    (repo / "frontend-vue/dist").mkdir(parents=True)
    (repo / "frontend-vue/dist/index.html").write_text("shared")
    dist, strategy = reg.pick_dist(worktree, repo)
    assert strategy == "worktree-build"
    assert dist == worktree / "frontend-vue/dist"


def test_pick_dist_falls_back_to_the_shared_build(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "frontend-vue/dist").mkdir(parents=True)
    (repo / "frontend-vue/dist/index.html").write_text("shared")
    dist, strategy = reg.pick_dist(None, repo)
    assert strategy == "shared-build"
    assert dist == repo / "frontend-vue/dist"


def test_invalid_card_id_is_refused(home) -> None:
    with pytest.raises(reg.PreviewError):
        reg.start_preview("../escape", Path("/tmp"), None)


class FakeProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid


def fake_runtime(monkeypatch, tmp_path, pids, backend=True):
    sequence = iter(pids)
    monkeypatch.setattr(reg, "_spawn", lambda *a, **k: FakeProcess(next(sequence)))
    monkeypatch.setattr(reg, "_wait_http", lambda *a, **k: True)
    monkeypatch.setattr(reg, "_alive", lambda pid: True)
    monkeypatch.setattr(reg, "_port_free", lambda port: True)
    monkeypatch.setattr(
        reg,
        "resolve_frontend",
        lambda worktree, repo, root: {
            "dist": tmp_path / "dist",
            "index": "index.html",
            "strategy": "repo-static",
            "warning": "",
        },
    )
    monkeypatch.setattr(
        reg,
        "resolve_backend",
        lambda base: {
            "kind": "module",
            "cwd": base,
            "pythonpath": base,
            "args": ["-m", "app"],
            "health": "/api/health",
        }
        if backend
        else None,
    )
    monkeypatch.setattr(reg, "preview_script", lambda: Path("/x/preview_server.py"))


def test_start_is_idempotent_and_registers(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [1001, 1002])
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)

    first = reg.start_preview("t1", repo, None)
    second = reg.start_preview("t1", repo, None)

    assert first["url"] == second["url"]
    data = json.loads(reg.registry_path().read_text())
    assert data["items"]["t1"]["preview_pid"] == 1002
    assert data["items"]["t1"]["backend_pid"] == 1001


def test_stop_leaves_processes_it_does_not_own(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [2001, 2002])
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    reg.start_preview("t2", repo, None)

    kills: list[tuple[int, int]] = []
    monkeypatch.setattr(reg, "_owns", lambda pid, needle: False)
    monkeypatch.setattr(reg.os, "kill", lambda pid, sig: kills.append((pid, sig)))

    assert reg.stop_preview("t2")["status"] == "stopped"
    assert kills == []
    assert "t2" not in json.loads(reg.registry_path().read_text())["items"]


def test_list_previews_reports_liveness(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [3001, 3002])
    repo = tmp_path / "repo"
    (repo / "backend").mkdir(parents=True)
    reg.start_preview("t3", repo, None)
    listing = reg.list_previews()
    assert listing["count"] == 1
    assert listing["items"]["t3"]["status"] == "running"


# --- discovery: repositories that are not uCore-shaped -----------------------


def test_resolve_frontend_builds_a_sibling_vite_app(tmp_path, monkeypatch) -> None:
    repo = tmp_path / "Groovebox"
    app = repo / "groovebox-vue"
    app.mkdir(parents=True)
    (app / "index.html").write_text("<!doctype html>")
    (app / "vite.config.ts").write_text("export default {}")
    built: list[Path] = []

    def fake_build(source, out):
        built.append(source)
        out.mkdir(parents=True, exist_ok=True)
        (out / "index.html").write_text("built")

    monkeypatch.setattr(reg, "build_frontend", fake_build)
    result = reg.resolve_frontend(None, repo, tmp_path / "runtime")
    assert result["strategy"] == "repo-build"
    assert built == [app]
    assert (tmp_path / "runtime" / "dist" / "index.html").is_file()
    assert "groovebox-vue" in result["warning"]


def test_resolve_frontend_uses_the_backend_served_build(tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / "app" / "static").mkdir(parents=True)
    (repo / "app" / "static" / "index.html").write_text("static")
    result = reg.resolve_frontend(None, repo, tmp_path / "runtime")
    assert result["strategy"] == "repo-static"
    assert result["dist"] == repo / "app" / "static"
    assert result["index"] == "index.html"


def test_resolve_frontend_falls_back_to_a_demo_page(tmp_path) -> None:
    repo = tmp_path / "uCode"
    demo = repo / "packages" / "viewport-renderer" / "demo"
    demo.mkdir(parents=True)
    (demo / "index.html").write_text('<script src="../dist/index.global.js"></script>')
    result = reg.resolve_frontend(None, repo, tmp_path / "runtime")
    assert result["strategy"] == "demo-static"
    assert result["dist"] == repo / "packages" / "viewport-renderer"
    assert result["index"] == "demo/index.html"


def test_resolve_frontend_refuses_a_repository_with_no_surface(tmp_path) -> None:
    repo = tmp_path / "cli-only"
    repo.mkdir()
    (repo / "README.md").write_text("no web here")
    with pytest.raises(reg.PreviewError, match="no web surface"):
        reg.resolve_frontend(None, repo, tmp_path / "runtime")


def test_resolve_backend_reads_the_uCore_shape(tmp_path) -> None:
    repo = tmp_path / "uCore"
    (repo / "backend" / "app").mkdir(parents=True)
    (repo / "backend" / "app" / "__main__.py").write_text("")
    spec = reg.resolve_backend(repo)
    assert spec["kind"] == "module"
    assert spec["cwd"] == repo / "backend"
    assert spec["args"] == ["-m", "app"]


def test_resolve_backend_detects_a_fastapi_app(tmp_path) -> None:
    repo = tmp_path / "Groovebox"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")
    spec = reg.resolve_backend(repo)
    assert spec["kind"] == "uvicorn"
    assert spec["cwd"] == repo
    assert "app.main:app" in spec["args"]


def test_resolve_backend_returns_none_without_a_server(tmp_path) -> None:
    assert reg.resolve_backend(tmp_path) is None


def test_pick_python_prefers_a_repository_venv(tmp_path, monkeypatch) -> None:
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("#!/bin/sh\n")
    monkeypatch.setattr(reg, "HOST_PYTHONS", ())

    class Done:
        returncode = 0

    monkeypatch.setattr(reg.subprocess, "run", lambda *a, **k: Done())
    assert reg.pick_python(tmp_path, "uvicorn") == str(venv / "python")


def test_pick_python_falls_back_to_a_host_interpreter(tmp_path, monkeypatch) -> None:
    host = tmp_path / "host-python3"
    host.write_text("#!/bin/sh\n")
    monkeypatch.setattr(reg, "HOST_PYTHONS", (str(host),))
    monkeypatch.setattr(reg.shutil, "which", lambda name: None)

    def fake_run(args, **kwargs):
        class Done:
            returncode = 0 if args[0] == str(host) else 1

        return Done()

    monkeypatch.setattr(reg.subprocess, "run", fake_run)
    assert reg.pick_python(tmp_path, "uvicorn") == str(host)


def test_pick_python_skips_interpreters_that_cannot_import(tmp_path, monkeypatch) -> None:
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("#!/bin/sh\n")
    system = tmp_path / "python3"
    system.write_text("#!/bin/sh\n")
    monkeypatch.setattr(reg, "HOST_PYTHONS", ())
    monkeypatch.setattr(reg.shutil, "which", lambda name: str(system))

    def fake_run(args, **kwargs):
        class Done:
            returncode = 0 if args[0] == str(system) else 1

        return Done()

    monkeypatch.setattr(reg.subprocess, "run", fake_run)
    assert reg.pick_python(tmp_path, "uvicorn") == str(system)


def test_pick_python_refuses_when_nothing_can_import(tmp_path, monkeypatch) -> None:
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("#!/bin/sh\n")
    monkeypatch.setattr(reg, "HOST_PYTHONS", ())

    class Failed:
        returncode = 1

    monkeypatch.setattr(reg.subprocess, "run", lambda *a, **k: Failed())
    monkeypatch.setattr(reg.shutil, "which", lambda name: None)
    with pytest.raises(reg.PreviewError, match="can import uvicorn"):
        reg.pick_python(tmp_path, "uvicorn")


def test_static_preview_registers_without_a_backend(home, monkeypatch, tmp_path) -> None:
    fake_runtime(monkeypatch, tmp_path, [4001], backend=False)
    repo = tmp_path / "uCode"
    repo.mkdir()
    result = reg.start_preview("t4", repo, None)
    assert result["static_only"] is True
    assert result["backend_port"] is None
    assert result["backend_kind"] is None
    assert "no card backend" in result["warning"]
    entry = json.loads(reg.registry_path().read_text())["items"]["t4"]
    assert entry["backend_pid"] is None
    assert reg.stop_preview("t4")["status"] == "stopped"


# --- preview host: static-only and relative index ---------------------------


def load_preview_server():
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "scripts" / "preview_server.py"
    spec = importlib.util.spec_from_file_location("ucore_preview_server", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_resolve_frontend_finds_a_repository_shell(tmp_path) -> None:
    repo = tmp_path / "uCode"
    (repo / "shell").mkdir(parents=True)
    (repo / "shell" / "index.html").write_text("<!doctype html>")
    (repo / "library").mkdir()
    result = reg.resolve_frontend(None, repo, tmp_path / "runtime")
    assert result["strategy"] == "repo-shell"
    assert result["dist"] == repo
    assert result["index"] == "shell/index.html"
    assert "repository root" in result["warning"]


async def test_preview_host_refuses_dotfiles_and_node_modules(tmp_path) -> None:
    from aiohttp.test_utils import TestClient, TestServer

    server = load_preview_server()
    (tmp_path / "shell").mkdir()
    (tmp_path / "shell" / "index.html").write_text("<h1>shell</h1>")
    (tmp_path / ".env").write_text("SECRET=1")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "lib.js").write_text("x")

    client = TestClient(TestServer(server.build_app(tmp_path, "", "shell/index.html")))
    await client.start_server()
    try:
        page = await client.get("/shell/index.html")
        assert page.status == 200

        env = await client.get("/.env")
        assert env.status == 404
        module = await client.get("/node_modules/lib.js")
        assert module.status == 404

        root = await client.get("/", allow_redirects=False)
        assert root.status in (301, 302)
        assert root.headers["Location"].endswith("/shell/index.html")
    finally:
        await client.close()


async def test_preview_host_serves_a_symlinked_bundle(tmp_path) -> None:
    """pnpm-style dist links are the repository's own output, not an escape."""
    import os

    from aiohttp.test_utils import TestClient, TestServer

    server = load_preview_server()
    outside = tmp_path / "real-dist"
    outside.mkdir()
    (outside / "index.global.js").write_text("window.bundle = 1")
    package = tmp_path / "package"
    demo = package / "demo"
    demo.mkdir(parents=True)
    (demo / "index.html").write_text('<script src="../dist/index.global.js"></script>')
    os.symlink(outside, package / "dist")

    client = TestClient(TestServer(server.build_app(package, "", "demo/index.html")))
    await client.start_server()
    try:
        bundle = await client.get("/dist/index.global.js")
        assert bundle.status == 200
        assert "javascript" in bundle.headers["Content-Type"]
        assert "window.bundle" in await bundle.text()
    finally:
        await client.close()


async def test_preview_host_serves_a_demo_without_a_backend(tmp_path) -> None:
    from aiohttp.test_utils import TestClient, TestServer

    server = load_preview_server()
    dist = tmp_path / "dist"
    (dist / "demo").mkdir(parents=True)
    (dist / "demo" / "index.html").write_text("<h1>demo</h1>")
    (dist / "asset.js").write_text("console.log(1)")

    client = TestClient(TestServer(server.build_app(dist, "", "demo/index.html")))
    await client.start_server()
    try:
        api = await client.get("/api/approvals")
        assert api.status == 404
        assert "no card backend" in (await api.json())["error"]

        root = await client.get("/", allow_redirects=False)
        assert root.status in (301, 302)
        assert root.headers["Location"].endswith("/demo/index.html")

        page = await client.get("/demo/index.html")
        assert page.status == 200
        assert "demo" in await page.text()

        asset = await client.get("/asset.js")
        assert asset.status == 200
    finally:
        await client.close()
