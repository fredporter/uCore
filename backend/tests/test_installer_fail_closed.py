"""Existing installer simulations fail closed.

Every path that used to clone, ``pip install``, ``npm install`` or ``rm -rf`` on an
operator's behalf now refuses and says why. The test refuses to run a subprocess at
all — ``subprocess.run`` and ``subprocess.check_output`` raise if touched — so a
simulation that quietly shells out again fails here rather than on a host.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api.catalog import setup_routes as setup_catalog_routes
from app.services.package_manager.models import PackageInfo, PackageStatus
from app.services.package_manager.package_manager import PackageManager
from app.snackbar.modules import extensions


@pytest.fixture(autouse=True)
def no_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any subprocess spawn during these tests is a failure, not a side effect."""

    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"subprocess spawn attempted: {args!r} {kwargs!r}")

    monkeypatch.setattr(subprocess, "run", explode)
    monkeypatch.setattr(subprocess, "check_output", explode)


def _ext(repo: str = "uCode") -> dict:
    return {"id": "ucode", "repo": repo, "manifest_path": None}


def test_extension_install_refuses_and_runs_nothing(tmp_path: Path):
    success, message = extensions._install_extension(_ext())

    assert success is False
    assert "reviewed catalogue" in message
    assert "POST /api/catalogue/{id}/install" in message


def test_extension_install_commands_refuse_and_run_nothing(tmp_path: Path):
    success, message = extensions._run_install_commands(tmp_path, _ext())

    assert success is False
    assert "No repository was cloned" in message


def test_extension_repair_refuses_and_removes_nothing(tmp_path: Path):
    repo = tmp_path / "uCode"
    repo.mkdir()
    marker = repo / "keep-me.txt"
    marker.write_text("still here", encoding="utf-8")

    success, message = extensions._repair_extension(_ext())

    assert success is False
    assert "No files were removed" in message
    assert marker.read_text(encoding="utf-8") == "still here"


def test_extension_status_never_claims_running_from_a_persisted_flag():
    entry = {"enabled": True, "is_installed": True}

    assert extensions._derive_status(entry) == "installed"
    assert extensions._derive_status({"enabled": True, "is_installed": False}) == "available"


@pytest.fixture
async def extensions_client():
    app = web.Application()
    extensions.register(app)
    started = TestClient(TestServer(app))
    await started.start_server()
    try:
        yield started
    finally:
        await started.close()


async def test_extension_routes_answer_with_a_refusal_not_a_404(extensions_client):
    installed = await extensions_client.post("/api/extensions/ucode/install")
    assert installed.status == 200
    body = await installed.json()
    assert body["success"] is False
    assert "reviewed catalogue" in body["message"]

    repaired = await extensions_client.post("/api/extensions/ucode/repair")
    assert repaired.status == 200
    assert (await repaired.json())["success"] is False


def _manager(tmp_path: Path) -> PackageManager:
    return PackageManager(packages_dir=tmp_path / "packages")


def _installed(tmp_path: Path, *, checksum: str | None = None) -> tuple[PackageManager, Path]:
    manager = _manager(tmp_path)
    payload = tmp_path / "payload.bin"
    payload.write_bytes(b"installed bytes\n")
    manager.installed_packages["demo"] = PackageInfo(
        name="demo",
        version="1.0.0",
        status=PackageStatus.INSTALLED,
        installed_path=str(payload),
        checksum=checksum,
    )
    return manager, payload


def test_remove_package_changes_nothing(tmp_path: Path):
    manager, payload = _installed(tmp_path)

    result = manager.remove_package("demo")

    assert result.success is False
    assert "data-preserving removal" in result.message
    assert "demo" in manager.installed_packages
    assert manager.installed_packages["demo"].status is PackageStatus.INSTALLED
    assert manager.installed_packages["demo"].installed_path == str(payload)
    assert payload.read_bytes() == b"installed bytes\n"
    assert not (tmp_path / "packages" / "installed.json").exists()


def test_check_integrity_without_a_recorded_checksum_is_false(tmp_path: Path):
    manager, _ = _installed(tmp_path, checksum=None)

    assert manager.check_integrity("demo") is False
    assert manager.check_integrity("not-installed") is False


def test_check_integrity_verifies_the_recorded_checksum(tmp_path: Path):
    payload_bytes = b"installed bytes\n"
    manager, payload = _installed(
        tmp_path, checksum=hashlib.sha256(payload_bytes).hexdigest()
    )

    assert manager.check_integrity("demo") is True

    payload.write_bytes(b"tampered\n")

    assert manager.check_integrity("demo") is False


@pytest.fixture
async def catalog_client():
    app = web.Application()
    setup_catalog_routes(app)
    started = TestClient(TestServer(app))
    await started.start_server()
    try:
        yield started
    finally:
        await started.close()


async def test_catalog_sync_refuses_with_501(catalog_client):
    response = await catalog_client.post("/api/catalog/sync")

    assert response.status == 501
    body = await response.json()
    assert body["status"] == "not-implemented"
    assert "not implemented" in body["error"]
