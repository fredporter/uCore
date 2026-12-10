"""Application installer tests: stage, verify, activate, update, rollback.

The installer is the only writer of an installed application payload. These tests
prove the fail-closed paths: a bad artifact never reaches staging, a tampered staged
byte never activates, a refused install leaves ``active.json`` untouched, a rollback
restores recorded bytes and keeps both trees, and an application the host already
provides is refused rather than duplicated.

They also drive the API surface, because a refusal an operator cannot see is not a
refusal.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api.catalogue_api import register_catalogue_routes
from app.core.settings import settings
from app.services.app_catalogue import installer
from app.services.app_catalogue.manifest import CATALOGUE_SCHEMA, find_entry, load_catalogue

REPO_ROOT = Path(__file__).resolve().parents[2]
V1 = b"demo payload version one\n"
V2 = b"demo payload version two\n"


@pytest.fixture(autouse=True)
def udos_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep every mutable application path inside the test sandbox."""
    home = tmp_path / "udos_home"
    monkeypatch.setattr(settings, "udos_home", home)
    return home


def _depot(tmp_path: Path, data: bytes, *, name: str = "demo-1.0.0.tar.gz") -> Path:
    depot = tmp_path / "depot"
    (depot / "artifacts").mkdir(parents=True, exist_ok=True)
    (depot / "artifacts" / name).write_bytes(data)
    return depot


def _entry(
    data: bytes,
    *,
    version: str = "1.0.0",
    artifact: str = "demo-1.0.0",
    **overrides: object,
) -> dict:
    entry: dict = {
        "id": "demo-app",
        "name": "Demo App",
        "type": "application",
        "owner": "uCore Engineering",
        "review_status": "reviewed",
        "reviewed_at": "2026-12-10",
        "licence": "MIT",
        "provenance": {"source": "https://example.test/demo", "attribution": "Demo project"},
        "release": {
            "source": "depot",
            "version": version,
            "artifact": artifact,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "signature": None,
        },
        "platform": {"os": ["macos", "linux"], "cpu": ["arm64", "x86_64"]},
        "requirements": {"host_tools": [], "runtime": "native-binary", "disk_bytes": 4096},
        "conflicts_with": [],
    }
    entry.update(overrides)
    return entry
def test_install_walks_every_step_and_activates(tmp_path: Path, udos_home: Path):
    depot = _depot(tmp_path, V1)

    result = installer.install(_entry(V1), depot_root=depot)

    assert [step["step"] for step in result["steps"]] == [
        "admit",
        "download",
        "verify",
        "manifest",
        "reverify",
        "install",
        "activate",
        "release",
    ]
    assert result["state"] == "ready"

    root = udos_home / "apps" / "demo-app"
    active = json.loads((root / "active.json").read_text(encoding="utf-8"))
    assert active["version"] == "1.0.0"
    assert active["state"] == "ready"
    assert active["previous"] is None
    assert (root / "payload" / "1.0.0" / "demo-1.0.0.tar.gz").read_bytes() == V1

    manifest = json.loads(
        (root / "payload" / "1.0.0" / "install-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["source_sha256"] == hashlib.sha256(V1).hexdigest()
    assert manifest["totals"] == {"files": 1, "bytes": len(V1)}

    assert installer.status(_entry(V1))["state"] == "ready"


def test_digest_mismatch_is_refused_before_any_write(tmp_path: Path, udos_home: Path):
    depot = _depot(tmp_path, V1)
    entry = _entry(V1)
    entry["release"]["sha256"] = "0" * 64

    with pytest.raises(installer.AppVerificationFailed) as excinfo:
        installer.install(entry, depot_root=depot)

    assert "0" * 64 in str(excinfo.value)
    assert not (udos_home / "apps" / "demo-app").exists()
    assert not (udos_home / "apps" / "staging" / "demo-app").exists()


def test_a_tampered_staged_byte_never_activates(
    tmp_path: Path, udos_home: Path, monkeypatch: pytest.MonkeyPatch
):
    depot = _depot(tmp_path, V1)
    real = installer._verify_tree

    def tamper(directory: Path, files: list[dict], *, app_id: str) -> None:
        for item in files:
            (directory / item["path"]).write_bytes(b"tampered after the manifest")
        return real(directory, files, app_id=app_id)

    monkeypatch.setattr(installer, "_verify_tree", tamper)

    with pytest.raises(installer.AppVerificationFailed):
        installer.install(_entry(V1), depot_root=depot)

    root = udos_home / "apps" / "demo-app"
    assert not (root / "active.json").exists()
    attempt = json.loads((root / "last-attempt.json").read_text(encoding="utf-8"))
    assert attempt["failed_step"] == "manifest"
    assert attempt["id"] == "demo-app"


def test_update_then_rollback_restores_the_previous_bytes_and_keeps_both_trees(
    tmp_path: Path, udos_home: Path
):
    first = _depot(tmp_path, V1)
    second = _depot(tmp_path / "two", V2, name="demo-2.0.0.tar.gz")

    installer.install(_entry(V1), depot_root=first)
    update = installer.install(
        _entry(V2, version="2.0.0", artifact="demo-2.0.0"),
        depot_root=second,
    )
    assert update["state"] == "updating"
    assert update["active"]["previous"]["version"] == "1.0.0"

    result = installer.rollback(_entry(V1))

    assert result["rolled_back_from"] == "2.0.0"
    assert result["rolled_back_to"] == "1.0.0"

    root = udos_home / "apps" / "demo-app"
    assert (root / "payload" / "1.0.0" / "demo-1.0.0.tar.gz").read_bytes() == V1
    assert (root / "payload" / "2.0.0" / "demo-2.0.0.tar.gz").read_bytes() == V2
    assert (root / "previous" / "1.0.0" / "demo-1.0.0.tar.gz").read_bytes() == V1
    assert installer.status(_entry(V1))["state"] == "ready"

def test_status_reports_unverified_after_on_disk_tampering(tmp_path: Path, udos_home: Path):
    depot = _depot(tmp_path, V1)
    installer.install(_entry(V1), depot_root=depot)
    payload = udos_home / "apps" / "demo-app" / "payload" / "1.0.0" / "demo-1.0.0.tar.gz"
    payload.write_bytes(b"changed behind the pointer")

    report = installer.status(_entry(V1))

    assert report["state"] == "unverified"
    assert report["verified"] is False
    assert report["unverified_files"] == ["demo-1.0.0.tar.gz"]

    with pytest.raises(installer.AppVerificationFailed):
        installer.verify(_entry(V1))


def test_a_python_package_runtime_is_refused(tmp_path: Path, udos_home: Path):
    depot = _depot(tmp_path, V1)

    with pytest.raises(installer.AppInstallError) as excinfo:
        installer.install(
            _entry(V1, requirements={"host_tools": [], "runtime": "python-package", "disk_bytes": 0}),
            depot_root=depot,
        )

    assert "second managed environment" in str(excinfo.value)
    assert not (udos_home / "apps" / "demo-app").exists()


def test_a_conflict_with_a_present_host_tool_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    depots = _depot(tmp_path, V1)
    monkeypatch.setattr(installer.shutil, "which", lambda name: "/opt/homebrew/bin/ollama")

    with pytest.raises(installer.AppInstallError) as excinfo:
        installer.install(_entry(V1, conflicts_with=["host-tool:ollama"]), depot_root=depots)

    assert "host-tool:ollama" in str(excinfo.value)


def test_a_host_provided_application_is_never_installed():
    ollama = find_entry(load_catalogue(), "ollama")

    with pytest.raises(installer.AppInstallError) as excinfo:
        installer.install(ollama)

    assert "provided by the host" in str(excinfo.value)


def _model_entry() -> dict:
    return {
        "id": "demo-model",
        "name": "Demo Model",
        "type": "model",
        "owner": "uCore Engineering",
        "review_status": "reviewed",
        "reviewed_at": "2026-12-10",
        "licence": "Apache-2.0",
        "provenance": {"source": "https://example.test/demo", "attribution": "Demo project"},
        "release": {
            "source": "ollama",
            "version": None,
            "signature": None,
            "model_ref": "demo:1b",
            "expected_digest": "b" * 64,
        },
        "platform": {"os": ["macos", "linux"], "cpu": ["arm64", "x86_64"]},
        "requirements": {
            "host_tools": ["ollama"],
            "runtime": "native-binary",
            "disk_bytes": 600_000_000,
            "memory_bytes": 2_000_000_000,
        },
        "conflicts_with": [],
    }


def test_a_model_entry_is_refused_by_the_app_installer_with_a_job_pointer():
    with pytest.raises(installer.AppInstallError) as excinfo:
        installer.install(_model_entry())

    message = str(excinfo.value)
    assert "Ollama-owned" in message
    assert "/api/assistant/models/pull" in message


def test_rollback_without_a_previous_version_is_refused(tmp_path: Path):
    depot = _depot(tmp_path, V1)
    installer.install(_entry(V1), depot_root=depot)

    with pytest.raises(installer.AppRollbackUnavailable):
        installer.rollback(_entry(V1))


def test_removal_is_refused_with_a_reason(tmp_path: Path):
    refusal = installer.refuse_removal(_entry(V1))

    assert refusal["removable"] is False
    assert "A03" in refusal["reason"]


def test_install_target_inside_the_repository_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    depot = _depot(tmp_path, V1)
    monkeypatch.setattr(settings, "udos_home", REPO_ROOT / "tmp-apps-home")

    with pytest.raises(installer.AppDestinationRefused):
        installer.install(_entry(V1), depot_root=depot)

    assert not (REPO_ROOT / "tmp-apps-home").exists()

def _identity(capability: bool) -> dict:
    return {"publishing_capabilities": {"manage_applications": capability}}


def _catalogue_file(tmp_path: Path, *entries: dict) -> Path:
    path = tmp_path / "app-catalogue.json"
    path.write_text(
        json.dumps(
            {
                "schema": CATALOGUE_SCHEMA,
                "schema_version": 1,
                "reviewed": "2026-12-10",
                "owner": "uCore Engineering",
                "entries": list(entries),
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
async def client():
    app = web.Application()
    register_catalogue_routes(app)
    started = TestClient(TestServer(app))
    await started.start_server()
    try:
        yield started
    finally:
        await started.close()


async def test_catalogue_routes_require_the_application_capability(
    client, monkeypatch: pytest.MonkeyPatch
):
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(False))

    assert (await client.post("/api/catalogue/demo-app/install")).status == 403
    assert (await client.post("/api/catalogue/demo-app/verify")).status == 403
    assert (await client.post("/api/catalogue/demo-app/rollback")).status == 403
    assert (await client.delete("/api/catalogue/demo-app")).status == 403


async def test_catalogue_api_installs_and_reports_every_step(
    client, tmp_path: Path, udos_home: Path, monkeypatch: pytest.MonkeyPatch
):
    from app.api import catalogue_api
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(True))
    depot = _depot(tmp_path, V1)
    monkeypatch.setattr(installer, "DEFAULT_DEPOT_ROOT", depot)
    monkeypatch.setattr(catalogue_api, "CATALOGUE_PATH", _catalogue_file(tmp_path, _entry(V1)))

    listing = await client.get("/api/catalogue")
    assert listing.status == 200
    body = await listing.json()
    assert body["count"] == 1
    assert body["entries"][0]["state"] == "available"
    assert body["entries"][0]["installable"] is True

    installed = await client.post("/api/catalogue/demo-app/install")
    assert installed.status == 200
    payload = await installed.json()
    assert payload["success"] is True
    assert [step["step"] for step in payload["steps"]][-1] == "release"
    assert payload["active"]["version"] == "1.0.0"

    entry = await client.get("/api/catalogue/demo-app")
    assert entry.status == 200
    described = await entry.json()
    assert described["state"] == "ready"
    assert described["installed"]["state"] == "ready"


async def test_catalogue_api_answers_409_when_the_payload_was_tampered(
    client, tmp_path: Path, udos_home: Path, monkeypatch: pytest.MonkeyPatch
):
    from app.api import catalogue_api
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(True))
    depot = _depot(tmp_path, V1)
    monkeypatch.setattr(installer, "DEFAULT_DEPOT_ROOT", depot)
    monkeypatch.setattr(catalogue_api, "CATALOGUE_PATH", _catalogue_file(tmp_path, _entry(V1)))

    assert (await client.post("/api/catalogue/demo-app/install")).status == 200
    (udos_home / "apps" / "demo-app" / "payload" / "1.0.0" / "demo-1.0.0.tar.gz").write_bytes(
        b"tampered"
    )

    response = await client.post("/api/catalogue/demo-app/verify")

    assert response.status == 409
    assert "no longer match" in (await response.json())["error"]


async def test_catalogue_api_refuses_a_host_provided_application(
    client, monkeypatch: pytest.MonkeyPatch
):
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(True))

    response = await client.post("/api/catalogue/ollama/install")

    assert response.status == 409
    assert "provided by the host" in (await response.json())["error"]


async def test_catalogue_api_refuses_removal_with_501(
    client, monkeypatch: pytest.MonkeyPatch
):
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(True))

    response = await client.delete("/api/catalogue/ollama")

    assert response.status == 501
    body = await response.json()
    assert body["success"] is False
    assert body["removable"] is False
    assert "A03" in body["reason"]


async def test_catalogue_api_rejects_an_unknown_type_and_an_unknown_id(client):
    bad_type = await client.get("/api/catalogue", params={"type": "container"})
    assert bad_type.status == 400

    missing = await client.get("/api/catalogue/not-an-app")
    assert missing.status == 404



def test_failed_attempt_records_explicit_mission_never_active(
    tmp_path: Path, udos_home: Path, monkeypatch: pytest.MonkeyPatch
):
    mission_id = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
    depot = _depot(tmp_path, V1)
    real = installer._verify_tree

    def tamper(directory: Path, files: list[dict], *, app_id: str) -> None:
        for item in files:
            (directory / item["path"]).write_bytes(b"tampered after the manifest")
        return real(directory, files, app_id=app_id)

    monkeypatch.setattr(installer, "_verify_tree", tamper)
    with pytest.raises(installer.AppVerificationFailed):
        installer.install(_entry(V1), depot_root=depot, mission_id=mission_id)

    root = udos_home / "apps" / "demo-app"
    assert not (root / "active.json").exists()
    attempt = json.loads((root / "last-attempt.json").read_text(encoding="utf-8"))
    assert attempt["mission_id"] == mission_id
    assert attempt["failed_step"] == "manifest"


def test_successful_install_result_carries_mission_but_active_stays_clean(
    tmp_path: Path, udos_home: Path
):
    mission_id = "b03bbc72-3588-413c-a398-4d2da1efaa2c"
    depot = _depot(tmp_path, V1)
    result = installer.install(_entry(V1), depot_root=depot, mission_id=mission_id)
    assert result["mission_id"] == mission_id
    active = json.loads(
        (udos_home / "apps" / "demo-app" / "active.json").read_text(encoding="utf-8")
    )
    assert "mission_id" not in active
