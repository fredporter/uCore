"""Edition installer tests: stage, verify, activate, rollback.

The installer is the only runtime module allowed to write an edition onto a
destination, and it has no default destination. These tests prove the fail-closed
paths: tampered bytes never activate, a refused destination never activates, a
failed pointer write leaves the previous pointer intact, and rollback never
deletes the tree it rolled back from.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app.api.knowledge_editions_api import register_knowledge_edition_routes
from app.core.settings import settings
from app.knowledge import editions
from app.knowledge.editions import (
    ACTIVE_POINTER_NAME,
    EDITION_SCHEMA,
    INSTALL_MANIFEST_NAME,
    EditionDestinationRefused,
    EditionRollbackUnavailable,
    EditionVerificationFailed,
    activate,
    rollback,
    stage,
    status,
    verify,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

ARTICLES_V1 = {
    "survival/water-purification.md": b"# Water purification\n\nBoil water.\n",
    "survival/fire.md": b"# Fire\n\nDry tinder first.\n",
}
ARTICLES_V2 = {
    "survival/water-purification.md": b"# Water purification\n\nBoil water for one minute.\n",
    "survival/fire.md": b"# Fire\n\nDry tinder first.\n",
}


@pytest.fixture(autouse=True)
def udos_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep every mutable edition path inside the test sandbox."""
    home = tmp_path / "udos_home"
    monkeypatch.setattr(settings, "udos_home", home)
    return home


def _payload(tmp_path: Path, articles: dict[str, bytes], name: str = "payload") -> Path:
    root = tmp_path / name
    for rel, data in articles.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def _manifest(articles: dict[str, bytes], *, edition_id: str = "core-2026-12", version: str = "1.0.0") -> dict:
    files = [
        {
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "licence": "CC0-1.0",
            "source": "uCore-Publish",
            "review_status": "reviewed",
        }
        for rel, data in articles.items()
    ]
    total = sum(entry["bytes"] for entry in files)
    return {
        "schema": EDITION_SCHEMA,
        "edition_id": edition_id,
        "edition": "core",
        "version": version,
        "released_at": "2026-12-01T00:00:00Z",
        "schema_version": 1,
        "reader_compatibility": {"modern": ">=1.0", "teletext": ">=1.0"},
        "mapping": {
            "topics": [
                {"id": "survival", "title": "Survival", "path": "survival/water-purification.md"}
            ]
        },
        "packs": [
            {
                "pack_id": "core-base",
                "edition": "core",
                "depends_on": [],
                "download_bytes": total,
                "installed_bytes": total,
                "licences": [
                    {"id": "CC0-1.0", "redistribution": "allowed", "attribution": "Not required"}
                ],
                "files": files,
            }
        ],
    }


def _write_manifest(tmp_path: Path, manifest: dict, name: str) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def _staged(tmp_path: Path, articles: dict[str, bytes], *, name: str, version: str = "1.0.0") -> dict:
    payload = _payload(tmp_path, articles, name=f"{name}-payload")
    path = _write_manifest(tmp_path, _manifest(articles, edition_id=name, version=version), f"{name}.json")
    return stage(path, payload, tmp_path / "udos_home" / "knowledge" / "editions" / "staging" / name)


def test_stage_writes_install_manifest_with_recomputed_totals(tmp_path: Path):
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")

    root = Path(staged["staging_root"])
    install = json.loads((root / INSTALL_MANIFEST_NAME).read_text(encoding="utf-8"))

    assert install["schema"] == "ucore-knowledge-install/1"
    assert install["edition_id"] == "core-one"
    assert install["source_manifest_digest"] == staged["source_manifest_digest"]
    assert install["staged_at"]
    assert install["totals"] == {
        "files": len(ARTICLES_V1),
        "bytes": sum(len(data) for data in ARTICLES_V1.values()),
    }
    assert [licence["id"] for licence in install["licences"]] == ["CC0-1.0"]
    assert (root / "survival" / "fire.md").read_bytes() == ARTICLES_V1["survival/fire.md"]

    verified = verify(root)
    assert verified["verified"] is True
    assert verified["totals"]["files"] == len(ARTICLES_V1)


def test_stage_refuses_payload_bytes_that_do_not_match_the_manifest(tmp_path: Path):
    payload = _payload(tmp_path, ARTICLES_V1)
    path = _write_manifest(tmp_path, _manifest(ARTICLES_V1), "core.json")
    (payload / "survival" / "fire.md").write_bytes(b"# Fire\n\nWet tinder.\n")

    with pytest.raises(EditionVerificationFailed, match=r"survival/fire\.md"):
        stage(path, payload, tmp_path / "udos_home" / "staging")

    assert not (tmp_path / "udos_home" / "staging" / INSTALL_MANIFEST_NAME).exists()


def test_tampered_staged_byte_never_activates(tmp_path: Path):
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")
    root = Path(staged["staging_root"])
    destination = tmp_path / "installed" / "edition"
    (root / "survival" / "fire.md").write_bytes(b"# Fire\n\nTampered.\n")

    with pytest.raises(EditionVerificationFailed, match=r"survival/fire\.md"):
        activate(root, destination)

    assert not (destination / ACTIVE_POINTER_NAME).exists()


def test_activate_status_and_rollback_keep_both_trees(tmp_path: Path):
    first = _staged(tmp_path, ARTICLES_V1, name="core-one")
    second = _staged(tmp_path, ARTICLES_V2, name="core-two", version="1.0.1")
    destination = tmp_path / "installed" / "edition"

    activated = activate(first, destination)
    assert (destination / ACTIVE_POINTER_NAME).is_file()
    assert activated["active"]["digest"] == first["source_manifest_digest"]
    assert activated["active"]["previous"] is None
    assert (destination / "survival" / "fire.md").read_bytes() == ARTICLES_V1["survival/fire.md"]

    # Second activation rotates ``previous`` to the edition that was live.
    rotated = activate(second, destination)
    previous = rotated["active"]["previous"]
    assert previous["digest"] == first["source_manifest_digest"]
    assert previous["edition_id"] == "core-one"
    retained = Path(previous["retained_at"])
    assert (retained / "survival" / "fire.md").read_bytes() == ARTICLES_V1["survival/fire.md"]

    report = status(destination)
    assert report["verified"] is True
    assert report["unverified_paths"] == []
    assert report["active"]["digest"] == second["source_manifest_digest"]
    assert report["totals"]["files"] == len(ARTICLES_V2)

    rolled_back = rollback(destination)
    assert rolled_back["rolled_back_from"] == second["source_manifest_digest"]
    assert rolled_back["rolled_back_to"] == first["source_manifest_digest"]

    restored = status(destination)
    assert restored["active"]["digest"] == first["source_manifest_digest"]
    assert restored["verified"] is True
    # Rollback restores the pointer and never deletes the tree it came from.
    assert (destination / "survival" / "water-purification.md").read_bytes() == ARTICLES_V1[
        "survival/water-purification.md"
    ]
    assert (Path(second["staging_root"]) / "survival" / "water-purification.md").read_bytes() == ARTICLES_V2[
        "survival/water-purification.md"
    ]


def test_rollback_without_a_previous_edition_is_refused(tmp_path: Path):
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")
    destination = tmp_path / "installed" / "edition"
    activate(staged, destination)

    with pytest.raises(EditionRollbackUnavailable, match=r"previous"):
        rollback(destination)

    with pytest.raises(EditionRollbackUnavailable, match=r"no active edition"):
        rollback(tmp_path / "installed" / "absent")


def test_rollback_is_reversible_and_restores_recorded_bytes(tmp_path: Path):
    first = _staged(tmp_path, ARTICLES_V1, name="core-one")
    second = _staged(tmp_path, ARTICLES_V2, name="core-two", version="1.0.1")
    destination = tmp_path / "installed" / "edition"
    activate(first, destination)
    activate(second, destination)

    back = rollback(destination)
    assert back["restored_paths"] == list(ARTICLES_V1)
    assert status(destination)["verified"] is True
    assert (destination / "survival" / "water-purification.md").read_bytes() == ARTICLES_V1[
        "survival/water-purification.md"
    ]

    # The tree rolled back from was retained, so a second rollback returns to it.
    forward = rollback(destination)
    assert forward["rolled_back_to"] == second["source_manifest_digest"]
    assert status(destination)["verified"] is True
    assert (destination / "survival" / "water-purification.md").read_bytes() == ARTICLES_V2[
        "survival/water-purification.md"
    ]


def test_rollback_refuses_when_the_previous_bytes_were_not_retained(tmp_path: Path):
    import shutil

    first = _staged(tmp_path, ARTICLES_V1, name="core-one")
    second = _staged(tmp_path, ARTICLES_V2, name="core-two", version="1.0.1")
    destination = tmp_path / "installed" / "edition"
    activate(first, destination)
    rotated = activate(second, destination)
    shutil.rmtree(Path(rotated["active"]["previous"]["retained_at"]))

    with pytest.raises(EditionRollbackUnavailable, match=r"retained"):
        rollback(destination)

    # The pointer still names the live edition; a refused rollback never half-applies.
    assert status(destination)["active"]["digest"] == second["source_manifest_digest"]
    assert status(destination)["verified"] is True


def test_status_reports_tampering_on_disk(tmp_path: Path):
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")
    destination = tmp_path / "installed" / "edition"
    activate(staged, destination)

    (destination / "survival" / "fire.md").write_bytes(b"# Fire\n\nEdited on disk.\n")

    report = status(destination)
    assert report["verified"] is False
    assert report["unverified_paths"] == ["survival/fire.md"]


def test_failed_pointer_replace_leaves_the_previous_pointer_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    first = _staged(tmp_path, ARTICLES_V1, name="core-one")
    second = _staged(tmp_path, ARTICLES_V2, name="core-two", version="1.0.1")
    destination = tmp_path / "installed" / "edition"
    activate(first, destination)
    pointer = destination / ACTIVE_POINTER_NAME
    before = json.loads(pointer.read_text(encoding="utf-8"))

    def _explode(src, dst):
        raise OSError("simulated failure between temp write and replace")

    monkeypatch.setattr(editions.os, "replace", _explode)

    with pytest.raises(OSError, match=r"simulated failure"):
        activate(second, destination)

    after = json.loads(pointer.read_text(encoding="utf-8"))
    assert after["digest"] == before["digest"] == first["source_manifest_digest"]
    assert sorted(p.name for p in destination.iterdir() if p.name.startswith(".")) == []


def test_destination_inside_the_repository_or_vault_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")

    with pytest.raises(EditionDestinationRefused, match=r"the repository"):
        activate(staged, REPO_ROOT / "tmp-edition-never-written")

    vault = tmp_path / "Vault"
    vault.mkdir()
    monkeypatch.setattr(settings, "vault_root", vault)
    with pytest.raises(EditionDestinationRefused, match=r"the Vault"):
        activate(staged, vault / "knowledge")


def test_canon_destination_needs_the_explicit_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    canon = tmp_path / "Public" / "global-knowledge"
    canon.mkdir(parents=True)
    monkeypatch.setattr(editions, "canon_roots", lambda: [canon.resolve()])
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")

    with pytest.raises(EditionDestinationRefused, match=r"Layer 0 canon"):
        activate(staged, canon)

    assert not (canon / ACTIVE_POINTER_NAME).exists()

    permitted = activate(staged, canon, allow_canon=True)
    assert permitted["active"]["digest"] == staged["source_manifest_digest"]
    assert (canon / ACTIVE_POINTER_NAME).is_file()
    assert (canon / "survival" / "fire.md").read_bytes() == ARTICLES_V1["survival/fire.md"]


def _identity(capability: bool) -> dict:
    return {"publishing_capabilities": {"manage_knowledge_canon": capability}}


@pytest.fixture
async def client():
    app = web.Application()
    register_knowledge_edition_routes(app)
    started = TestClient(TestServer(app))
    await started.start_server()
    try:
        yield started
    finally:
        await started.close()


async def test_edition_routes_require_the_administrator_capability(client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(False))

    resp = await client.post(
        "/api/knowledge/editions/stage",
        json={"manifest_path": "m.json", "payload_root": "p"},
    )
    assert resp.status == 403
    assert "administrator" in (await resp.json())["error"]

    resp = await client.post("/api/knowledge/editions/rollback", json={"destination": str(tmp_path)})
    assert resp.status == 403

    resp = await client.post("/api/knowledge/editions/activate", json={"destination": str(tmp_path)})
    assert resp.status == 403


async def test_edition_routes_stage_activate_and_report(client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(True))
    first = _staged(tmp_path, ARTICLES_V1, name="core-one")
    second = _staged(tmp_path, ARTICLES_V2, name="core-two", version="1.0.1")
    destination = tmp_path / "installed" / "edition"

    resp = await client.post(
        "/api/knowledge/editions/verify", json={"staging_root": first["staging_root"]}
    )
    assert resp.status == 200
    assert (await resp.json())["verified"]["verified"] is True

    resp = await client.post(
        "/api/knowledge/editions/activate",
        json={"staging_root": first["staging_root"], "destination": str(destination)},
    )
    assert resp.status == 200
    assert (await resp.json())["active"]["digest"] == first["source_manifest_digest"]

    resp = await client.post(
        "/api/knowledge/editions/activate",
        json={"staging_root": second["staging_root"], "destination": str(destination)},
    )
    assert resp.status == 200
    assert (await resp.json())["active"]["previous"]["edition_id"] == "core-one"

    resp = await client.get("/api/knowledge/editions/status", params={"destination": str(destination)})
    assert resp.status == 200
    report = await resp.json()
    assert report["active"]["edition_id"] == "core-two"
    assert report["verified"] is True

    resp = await client.post("/api/knowledge/editions/rollback", json={"destination": str(destination)})
    assert resp.status == 200
    assert (await resp.json())["rolled_back_to"] == first["source_manifest_digest"]


async def test_edition_routes_refuse_unsafe_destinations_and_bad_input(client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.services import identity

    monkeypatch.setattr(identity, "get_full_identity", lambda: _identity(True))
    staged = _staged(tmp_path, ARTICLES_V1, name="core-one")

    resp = await client.post(
        "/api/knowledge/editions/activate",
        json={"staging_root": staged["staging_root"], "destination": str(REPO_ROOT / "tmp-edition")},
    )
    assert resp.status == 403
    assert "the repository" in (await resp.json())["error"]

    resp = await client.post("/api/knowledge/editions/activate", json={"destination": str(tmp_path)})
    assert resp.status == 400

    resp = await client.get("/api/knowledge/editions/status")
    assert resp.status == 400

    resp = await client.post("/api/knowledge/editions/rollback", json={"destination": str(tmp_path)})
    assert resp.status == 409
