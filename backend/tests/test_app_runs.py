"""A02 durable app runs (S3): fake-runner lifecycle proof.

The fake runner stands in for Docker at the ``runner`` seam: it records the
``RunSpec``, writes output files into the mounted output dir, streams logs
(including a credential value that must be scrubbed), and honours
kill/wait/remove. Secret values must appear in no DB row, log, or receipt.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from app.core.settings import settings
from app.services.app_catalogue.runs import (
    AppRunQueue,
    AppRunRefused,
    validate_input_path,
)

MISSION = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
SECRET_VALUE = "super-secret-token-value-1234"
IMAGE = "example.test/demo@sha256:" + "a" * 64


class FakeSecretStore:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = values if values is not None else {"DEMO_TOKEN": SECRET_VALUE}
        self.reads: list[tuple[str, str]] = []

    def get(self, key: str, default: str | None = None, actor: str = "system") -> str | None:
        self.reads.append((key, actor))
        return self.values.get(key, default)


class FakeRunner:
    def __init__(self, *, mode: str = "ok", exit_code: int = 0, log_lines: list[str] | None = None,
                 output_bytes: int = 0, hang: bool = False, daemon: bool = True, image: bool = True) -> None:
        self.mode = mode
        self.exit_code = exit_code
        self.log_lines = log_lines or ["starting", f"token={SECRET_VALUE}", "done"]
        self.output_bytes = output_bytes
        self.hang = hang
        self.daemon = daemon
        self.image = image
        self.specs: list[object] = []
        self.killed: list[str] = []
        self.removed: list[str] = []
        self.env_file_existed_at_create: bool | None = None
        self._done = asyncio.Event()
        self._container: str | None = None

    async def daemon_ok(self) -> bool:
        return self.daemon

    async def image_present(self, image: str) -> bool:
        return self.image

    async def create(self, spec: object) -> str:
        self.specs.append(spec)
        self._done.clear()
        env_file = getattr(spec, "env_file", None)
        self.env_file_existed_at_create = bool(env_file and Path(env_file).exists())
        self._container = "fake-container-1"
        return self._container

    async def start(self, container_id: str) -> None:
        output_dir = None
        for mount in self.specs[-1].mounts:  # type: ignore[attr-defined]
            if mount["kind"] == "output":
                output_dir = Path(mount["host"])
        if output_dir is not None:
            if self.mode == "ok":
                (output_dir / "result.txt").write_text("transformed\n", encoding="utf-8")
            if self.output_bytes:
                (output_dir / "big.bin").write_bytes(b"x" * self.output_bytes)
        if not self.hang:
            self._done.set()

    async def logs(self, container_id: str):
        for line in self.log_lines:
            yield line + "\n"
            await asyncio.sleep(0.01)
        if self.hang:
            await self._done.wait()

    async def wait(self, container_id: str) -> int:
        await self._done.wait()
        return self.exit_code

    async def kill(self, container_id: str, *, force: bool = False) -> None:
        self.killed.append(container_id)
        self._done.set()

    async def remove(self, container_id: str) -> None:
        self.removed.append(container_id)

    async def list_run_containers(self) -> list[tuple[str, str]]:
        return []

def _entry(*, credentials: list[str] | None = None, limits: dict | None = None) -> dict:
    return {
        "id": "demo-app", "name": "Demo App", "type": "application",
        "owner": "uCore Engineering", "review_status": "reviewed",
        "reviewed_at": "2026-12-10", "licence": "MIT",
        "provenance": {"source": "https://example.test/demo", "attribution": "Demo"},
        "release": {"source": "depot", "version": "1.0.0", "artifact": "demo-1.0.0", "sha256": "a" * 64, "bytes": 12, "signature": None},
        "platform": {"os": ["macos"], "cpu": ["arm64"]},
        "requirements": {"host_tools": ["docker"], "runtime": "native-binary", "disk_bytes": 1024},
        "conflicts_with": [],
        "execution": {
            "kind": "container", "image": IMAGE, "entrypoint": ["/usr/bin/demo"],
            "mounts": [
                {"name": "input", "kind": "input", "target": "/data/in", "access": "ro"},
                {"name": "output", "kind": "output", "target": "/data/out", "access": "rw"},
            ],
            "network": "none",
            "credentials": credentials if credentials is not None else ["DEMO_TOKEN"],
            "limits": limits or {"timeout_seconds": 30, "output_bytes": 1024 * 1024, "log_bytes": 1024 * 1024},
        },
    }


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "udos_home"
    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    monkeypatch.setattr(settings, "udos_home", root)
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "shared_vault_root", tmp_path / "shared")
    return root


def _queue(tmp_path: Path, runner: FakeRunner, *, store: FakeSecretStore | None = None, entry: dict | None = None) -> AppRunQueue:
    return AppRunQueue(tmp_path / "app-runs.db", runner=runner, secret_store=store or FakeSecretStore(), entry_provider=lambda app_id: entry or _entry(), verify_provider=lambda e: {"state": "ready"})


def _input_file(home: Path) -> Path:
    vault = Path(settings.vault_root)
    vault.mkdir(parents=True, exist_ok=True)
    path = vault / "note.md"
    path.write_text("hello input\n", encoding="utf-8")
    return path


def _db_dump(queue: AppRunQueue) -> str:
    conn = sqlite3.connect(str(queue.db_path))
    rows = conn.execute("SELECT sql FROM sqlite_master").fetchall()
    text = " ".join(str(r) for r in rows)
    # Dump every table's rows as text.
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for table in tables:
        for row in conn.execute(f"SELECT * FROM {table}"):
            text += " " + " ".join(str(v) for v in row)
    return text

@pytest.mark.asyncio
async def test_successful_run_receipt_outputs_and_secret_hygiene(home: Path, tmp_path: Path):
    runner = FakeRunner()
    queue = _queue(tmp_path, runner)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}], mission_id=MISSION)
    assert job["state"] == "queued" and job["kind"] == "app-run"
    assert job["mission_id"] == MISSION and job["credentials"] == ["DEMO_TOKEN"]
    done = await queue.process_next()
    assert done["state"] == "completed" and done["exit_code"] == 0
    assert done["mission_id"] == MISSION
    assert [o["path"] for o in done["outputs"]] == ["result.txt"]
    assert done["outputs"][0]["bytes"] == len("transformed\n")
    assert done["receipt"]["credentials"] == ["DEMO_TOKEN"]
    assert runner.env_file_existed_at_create is True
    assert runner.removed == ["fake-container-1"]
    logs = queue.read_logs(job["id"])
    assert logs["total_lines"] >= 2
    assert SECRET_VALUE not in "\n".join(logs["lines"])
    assert "[redacted]" in "\n".join(logs["lines"])
    assert SECRET_VALUE not in _db_dump(queue)
    receipt_text = (home / "runtime" / "apps" / "runs" / job["id"] / "receipt.json").read_text(encoding="utf-8")
    assert SECRET_VALUE not in receipt_text
    assert not (home / "runtime" / "apps" / "runs" / job["id"] / "env.list").exists()


@pytest.mark.asyncio
async def test_missing_credential_fails_pre_start(home: Path, tmp_path: Path):
    runner = FakeRunner()
    queue = _queue(tmp_path, runner, store=FakeSecretStore({}))
    source = _input_file(home)
    with pytest.raises(AppRunRefused, match="credential"):
        await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    assert runner.specs == []
    assert queue.list_jobs() == []


@pytest.mark.asyncio
async def test_missing_image_and_absent_daemon_refuse_409_shape(home: Path, tmp_path: Path):
    source = _input_file(home)
    queue = _queue(tmp_path, FakeRunner(image=False))
    with pytest.raises(AppRunRefused, match="never pulls"):
        await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    queue2 = _queue(tmp_path / "b", FakeRunner(daemon=False)) if False else _queue(tmp_path, FakeRunner(daemon=False))
    with pytest.raises(AppRunRefused, match="Docker daemon"):
        await queue2.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])

@pytest.mark.asyncio
async def test_timeout_kills_and_leaves_no_container(home: Path, tmp_path: Path):
    runner = FakeRunner(hang=True, log_lines=["working"])
    entry = _entry(limits={"timeout_seconds": 1, "output_bytes": 1024 * 1024, "log_bytes": 1024 * 1024})
    queue = _queue(tmp_path, runner, entry=entry)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    done = await queue.process_next()
    assert done["state"] == "timed_out"
    assert "Timed out" in (done["error"] or "")
    assert runner.killed and runner.removed == ["fake-container-1"]


@pytest.mark.asyncio
async def test_cancel_kills_running_container(home: Path, tmp_path: Path):
    runner = FakeRunner(hang=True, log_lines=["working"])
    entry = _entry(limits={"timeout_seconds": 30, "output_bytes": 1024 * 1024, "log_bytes": 1024 * 1024})
    queue = _queue(tmp_path, runner, entry=entry)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    task = asyncio.create_task(queue.process_next())
    await asyncio.sleep(0.3)
    cancelled = await queue.cancel(job["id"])
    assert cancelled["state"] in ("cancelling", "cancelled")
    done = await task
    assert done["state"] == "cancelled"
    assert SECRET_VALUE not in _db_dump(queue)


@pytest.mark.asyncio
async def test_output_cap_breach_kills(home: Path, tmp_path: Path):
    runner = FakeRunner(mode="ok", output_bytes=5000, hang=True)
    entry = _entry(limits={"timeout_seconds": 30, "output_bytes": 100, "log_bytes": 1024 * 1024})
    queue = _queue(tmp_path, runner, entry=entry)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    done = await queue.process_next()
    assert done["state"] == "failed"
    assert "Output exceeded" in (done["error"] or "")
    assert runner.killed


@pytest.mark.asyncio
async def test_log_cap_truncates_with_flag(home: Path, tmp_path: Path):
    runner = FakeRunner(log_lines=["x" * 5000])
    entry = _entry(limits={"timeout_seconds": 30, "output_bytes": 1024 * 1024, "log_bytes": 100})
    queue = _queue(tmp_path, runner, entry=entry)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    done = await queue.process_next()
    assert done["state"] == "completed"
    assert done["receipt"]["log_truncated"] is True
    logs = queue.read_logs(job["id"])
    assert logs["truncated"] is True
    assert sum(len(line) for line in logs["lines"]) <= 100


@pytest.mark.asyncio
async def test_nonzero_exit_is_failed_with_code(home: Path, tmp_path: Path):
    runner = FakeRunner(exit_code=3)
    queue = _queue(tmp_path, runner)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    done = await queue.process_next()
    assert done["state"] == "failed" and done["exit_code"] == 3

@pytest.mark.asyncio
async def test_restart_marks_running_failed_and_queued_resumes(home: Path, tmp_path: Path):
    runner = FakeRunner()
    queue = _queue(tmp_path, runner)
    source = _input_file(home)
    running = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    queued = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    queue._set(running["id"], state="running")
    queue._conn.close()
    reopened = AppRunQueue(queue.db_path, runner=FakeRunner(), secret_store=FakeSecretStore(), entry_provider=lambda app_id: _entry(), verify_provider=lambda e: {"state": "ready"})
    await reopened.start()
    try:
        await asyncio.sleep(0.6)
        assert reopened.get(running["id"])["state"] == "failed"
        assert "restart" in (reopened.get(running["id"])["error"] or "")
        assert reopened.get(queued["id"])["state"] == "completed"
    finally:
        await reopened.stop()


@pytest.mark.asyncio
async def test_explicit_retry_and_attempts_cap(home: Path, tmp_path: Path):
    runner = FakeRunner(exit_code=1)
    queue = _queue(tmp_path, runner)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    for _ in range(3):
        await queue.process_next()
        if queue.get(job["id"])["state"] == "failed":
            with_cap = False
            try:
                retried = await queue.retry(job["id"])
                with_cap = retried["attempts"] >= 3
            except ValueError:
                with_cap = True
            if with_cap and queue.get(job["id"])["attempts"] >= 3:
                break
    assert queue.get(job["id"])["attempts"] == 3
    with pytest.raises(ValueError, match="attempts cap"):
        await queue.retry(job["id"])


@pytest.mark.asyncio
async def test_queue_depth_cap(home: Path, tmp_path: Path):
    runner = FakeRunner()
    queue = _queue(tmp_path, runner)
    source = _input_file(home)
    for _ in range(20):
        await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    with pytest.raises(AppRunRefused, match="queue is full"):
        await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])


def test_input_path_boundaries(home: Path, tmp_path: Path):
    vault = Path(settings.vault_root)
    inside = _input_file(home)
    assert validate_input_path(str(inside), app_id="demo-app") == inside.resolve()
    repo_file = settings.data_dir / "../" / "x"  # placeholder never reached
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("nope", encoding="utf-8")
    with pytest.raises(AppRunRefused):
        validate_input_path(str(outside), app_id="demo-app")
    repo = Path(__file__).resolve().parents[2] / "config" / "app-catalogue.json"
    with pytest.raises(AppRunRefused):
        validate_input_path(str(repo), app_id="demo-app")
    link = vault / "link.md"
    link.symlink_to(inside)
    with pytest.raises(AppRunRefused, match="symlink"):
        validate_input_path(str(link), app_id="demo-app")


@pytest.mark.asyncio
async def test_undeclared_or_unknown_input_mount_refused(home: Path, tmp_path: Path):
    queue = _queue(tmp_path, FakeRunner())
    source = _input_file(home)
    with pytest.raises(AppRunRefused, match="mount"):
        await queue.enqueue("demo-app", inputs=[{"mount": "nope", "path": str(source)}])
    with pytest.raises(AppRunRefused, match="requires"):
        await queue.enqueue("demo-app", inputs=[])
