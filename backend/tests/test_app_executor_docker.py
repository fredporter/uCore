"""A02 Docker-gated integration proof (S7): real container lifecycle.

Skipped unless a Docker daemon is reachable. Builds the tiny fixture image
once from ``tests/fixtures/app_executor/`` (never pulled by the executor —
the test harness builds it, then the executor requires it by digest), then
proves: a real output file, network denied under ``none``, the credential
present inside the container but absent from captured logs, and the
container gone after the run and after cancel.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.settings import settings
from app.services.app_catalogue.runs import AppRunQueue
from tests.test_app_runs import FakeSecretStore, _entry, _input_file

pytestmark = pytest.mark.asyncio

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "app_executor"
IMAGE_TAG = "ucore-fixture-app:test"


def _docker_ok() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return subprocess.run(
            ["docker", "info"], capture_output=True, timeout=20, check=False
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.fixture(scope="module")
def fixture_image_digest() -> str:
    built = subprocess.run(
        ["docker", "build", "-q", "-t", IMAGE_TAG, str(FIXTURE_DIR)],
        capture_output=True, text=True, timeout=300, check=False,
    )
    assert built.returncode == 0, built.stderr
    image_id = built.stdout.strip().splitlines()[-1].strip()
    inspected = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image_id],
        capture_output=True, text=True, timeout=60, check=False,
    )
    digest = inspected.stdout.strip().removeprefix("sha256:")
    assert len(digest) == 64
    return f"{IMAGE_TAG.split(':')[0]}@sha256:{digest}"


@pytest.fixture()
def home(monkeypatch: pytest.MonkeyPatch):
    # Colima (macOS) shares $HOME into the VM; pytest's /private/var tmpdir is
    # not visible to the daemon (bind sources there fail "does not exist").
    # Production UDOS_HOME lives under ~/Code (visible), so sandbox under $HOME.
    import shutil as _shutil
    import uuid as _uuid

    root = Path.home() / ".ucore-test-app-executor" / _uuid.uuid4().hex
    vault = root / "vault"
    vault.mkdir(parents=True)
    monkeypatch.setattr(settings, "udos_home", root / "udos_home")
    monkeypatch.setattr(settings, "vault_root", vault)
    monkeypatch.setattr(settings, "shared_vault_root", root / "shared")
    yield root / "udos_home"
    _shutil.rmtree(root, ignore_errors=True)


def _docker_queue(db_path: Path, image: str, *, entrypoint: list[str] | None = None,
                  network: str = "none", timeout: int = 60) -> AppRunQueue:
    entry = _entry(credentials=["DEMO_TOKEN"], limits={
        "timeout_seconds": timeout, "output_bytes": 1024 * 1024, "log_bytes": 1024 * 1024,
    })
    entry["execution"]["image"] = image
    entry["execution"]["network"] = network
    if entrypoint is not None:
        entry["execution"]["entrypoint"] = entrypoint
    return AppRunQueue(
        db_path, secret_store=FakeSecretStore(),
        entry_provider=lambda app_id: entry, verify_provider=lambda e: {"state": "ready"},
    )


def _containers_left() -> str:
    result = subprocess.run(
        ["docker", "ps", "-a", "--filter", "label=ucore.app-run=1", "--format", "{{.Names}}"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    return result.stdout.strip()

@pytest.mark.skipif(not _docker_ok(), reason="Docker daemon not reachable")
async def test_real_container_transform_scrubs_secret_and_cleans_up(home: Path, fixture_image_digest: str):
    queue = _docker_queue(home.parent / 'app-runs.db', fixture_image_digest, entrypoint=["/usr/local/bin/fixture-app", "transform"])
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    done = await queue.process_next()
    # Include the scrubbed container logs on failure: without them a Linux
    # bind-mount/permission exit is undebuggable from CI output alone.
    assert done["state"] == "completed", (
        f"{done['error']} logs={queue.read_logs(job['id'])['lines']!r}"
    )
    assert done["exit_code"] == 0
    assert [o["path"] for o in done["outputs"]] == ["note.md"]
    output = (home / "runtime" / "apps" / "runs" / job["id"] / "output" / "note.md").read_text(encoding="utf-8")
    assert output == "HELLO INPUT\n"
    logs = "\n".join(queue.read_logs(job["id"])["lines"])
    assert "token-present:True" in logs
    assert "super-secret-token-value-1234" not in logs
    assert _containers_left() == ""


@pytest.mark.skipif(not _docker_ok(), reason="Docker daemon not reachable")
async def test_network_none_denies_loopback_probe(home: Path, fixture_image_digest: str):
    queue = _docker_queue(home.parent / 'app-runs.db', fixture_image_digest, entrypoint=["/usr/local/bin/fixture-app", "probe"])
    source = _input_file(home)
    await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    done = await queue.process_next()
    assert done["state"] == "failed"
    assert done["exit_code"] == 3
    logs = "\n".join(queue.read_logs(done["id"])["lines"])
    assert "probe: unreachable" in logs


@pytest.mark.skipif(not _docker_ok(), reason="Docker daemon not reachable")
async def test_cancel_removes_sleeping_container(home: Path, fixture_image_digest: str):
    queue = _docker_queue(home.parent / 'app-runs.db', fixture_image_digest, entrypoint=["/usr/local/bin/fixture-app", "sleep"], timeout=60)
    source = _input_file(home)
    job = await queue.enqueue("demo-app", inputs=[{"mount": "input", "path": str(source)}])
    task = asyncio.create_task(queue.process_next())
    await asyncio.sleep(3)
    await queue.cancel(job["id"])
    done = await task
    assert done["state"] == "cancelled"
    assert _containers_left() == ""
