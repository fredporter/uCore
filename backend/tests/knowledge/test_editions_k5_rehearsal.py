"""K5 staging rehearsal (uCore side): installer -> disposable Public root.

This is the rehearsal the K5 release record cites. It builds a bounded
fixture edition (two articles plus one JSON dataset carried as an ordinary
``.json`` payload file -- ``editions.py`` has no ``datasets`` field and this
test must not invent one), stages and verifies it, proves a tampered staged
byte never activates, activates it onto a disposable Public root, reads it
back through the Literature root (``UKNOWLEDGE_GLOBAL_ROOT``), and rolls
back to the prior edition's exact bytes.

The overlay lane then pins the three-layer precedence (Vault personal >
Shared community > activated canon) against that activated root through
the production ``KnowledgeOverlayResolver`` root resolution, proving the
canon bytes on disk never move when overlays are added or reverted.

Feed re-import needs the uCorePub codec (card ``98110`` C01); when it is
absent the feed lane records an explicit skip instead of a claim.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.core.settings import settings
from app.knowledge import editions
from app.knowledge.config import global_knowledge_root, shared_root, user_vault_root
from app.knowledge.editions import (
    ACTIVE_POINTER_NAME,
    EDITION_SCHEMA,
    EditionDestinationRefused,
    EditionVerificationFailed,
    activate,
    rollback,
    stage,
    status,
    verify,
)
from app.services.knowledge_overlay import KnowledgeOverlayResolver

REPO_ROOT = Path(__file__).resolve().parents[3]

WATER_V1 = b"# Water purification\n\nBoil water.\n"
WATER_V2 = b"# Water purification\n\nBoil water for one minute.\n"
FIRE = b"# Fire\n\nDry tinder first.\n"
DATASET_V1 = b'{"unit":"inch","to_cm":2.54}\n'
DATASET_V2 = b'{"unit":"inch","to_cm":2.5401}\n'

FILES_V1 = {
    "survival/water-purification.md": WATER_V1,
    "survival/fire.md": FIRE,
    "datasets/length-conversion.json": DATASET_V1,
}
FILES_V2 = {
    "survival/water-purification.md": WATER_V2,
    "survival/fire.md": FIRE,
    "datasets/length-conversion.json": DATASET_V2,
}


@pytest.fixture(autouse=True)
def udos_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "udos_home"
    monkeypatch.setattr(settings, "udos_home", home)
    return home


def _manifest(files: dict[str, bytes], *, edition_id: str, version: str) -> dict:
    entries = [
        {
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "licence": "CC0-1.0",
            "source": "uCore-Publish fixture",
            "review_status": "reviewed",
        }
        for rel, data in files.items()
    ]
    total = sum(entry["bytes"] for entry in entries)
    return {
        "schema": EDITION_SCHEMA,
        "edition_id": edition_id,
        "edition": "core",
        "version": version,
        "released_at": "2026-12-11T00:00:00Z",
        "schema_version": 1,
        "reader_compatibility": {"modern": ">=1.0", "teletext": ">=1.0"},
        "mapping": {
            "topics": [
                {"id": "survival", "title": "Survival", "path": "survival/water-purification.md"},
                {"id": "datasets", "title": "Datasets", "path": "datasets/length-conversion.json"},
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
                "files": entries,
            }
        ],
    }


def _staged(tmp_path: Path, files: dict[str, bytes], *, name: str, version: str) -> dict:
    payload = tmp_path / f"{name}-payload"
    for rel, data in files.items():
        target = payload / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest_path = tmp_path / f"{name}.json"
    manifest_path.write_text(
        json.dumps(_manifest(files, edition_id=name, version=version)), encoding="utf-8"
    )
    staging = tmp_path / "udos_home" / "knowledge" / "editions" / "staging" / name
    return stage(manifest_path, payload, staging)


def test_k5_rehearsal_stage_activate_read_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    public_root = tmp_path / "Public" / "global-knowledge"
    monkeypatch.setenv("UDOS_PUBLIC_ROOT", str(tmp_path / "Public"))

    v1 = _staged(tmp_path, FILES_V1, name="core-k5-v1", version="1.0.0")
    v2 = _staged(tmp_path, FILES_V2, name="core-k5-v2", version="1.0.1")

    # Stage -> verify: every byte matches the install manifest.
    checked = verify(v1)
    assert checked["verified"] is True
    assert checked["totals"] == {
        "files": len(FILES_V1),
        "bytes": sum(len(data) for data in FILES_V1.values()),
    }

    # Activate v1 onto the disposable Public root; Literature reads it there.
    activated = activate(v1, public_root)
    assert activated["active"]["digest"] == v1["source_manifest_digest"]
    assert activated["active"]["previous"] is None
    monkeypatch.setenv("UKNOWLEDGE_GLOBAL_ROOT", str(public_root))
    assert global_knowledge_root() == public_root
    assert (public_root / "datasets" / "length-conversion.json").read_bytes() == DATASET_V1
    assert json.loads(
        (public_root / "datasets" / "length-conversion.json").read_text(encoding="utf-8")
    ) == {"unit": "inch", "to_cm": 2.54}

    report = status(public_root)
    assert report["verified"] is True
    assert report["unverified_paths"] == []
    assert report["active"]["edition_id"] == "core-k5-v1"
    assert report["totals"]["files"] == len(FILES_V1)

    # Activate v2: v1 is retained under UDOS_HOME, never deleted.
    rotated = activate(v2, public_root)
    assert rotated["active"]["previous"]["edition_id"] == "core-k5-v1"
    retained = Path(rotated["active"]["previous"]["retained_at"])
    assert (retained / "datasets" / "length-conversion.json").read_bytes() == DATASET_V1
    assert status(public_root)["active"]["edition_id"] == "core-k5-v2"

    # Rollback restores v1's exact bytes and pointer.
    rolled = rollback(public_root)
    assert rolled["rolled_back_from"] == v2["source_manifest_digest"]
    assert rolled["rolled_back_to"] == v1["source_manifest_digest"]
    assert (public_root / "survival" / "water-purification.md").read_bytes() == WATER_V1
    assert (public_root / "datasets" / "length-conversion.json").read_bytes() == DATASET_V1
    assert status(public_root)["verified"] is True
    assert (public_root / ACTIVE_POINTER_NAME).is_file()


def test_k5_overlay_precedence_against_activated_canon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Vault (Layer 2) > Shared (Layer 1) > activated canon (Layer 0).

    The canon root is the *activated* disposable Public root, resolved
    through the production ``KnowledgeOverlayResolver`` defaults (env roots
    only), and the canon bytes on disk stay byte-identical throughout --
    overlaying and reverting never write into the activated edition.
    """
    public_root = tmp_path / "Public" / "global-knowledge"
    shared_vault = tmp_path / "Shared"
    vault = tmp_path / "Vault"
    monkeypatch.setenv("UDOS_PUBLIC_ROOT", str(tmp_path / "Public"))
    monkeypatch.setenv("UDOS_SHARED_ROOT", str(shared_vault))
    monkeypatch.setenv("UDOS_VAULT_ROOT", str(vault))
    monkeypatch.setattr(settings, "shared_vault_root", shared_vault)
    monkeypatch.setattr(settings, "vault_root", vault)

    staged = _staged(tmp_path, FILES_V1, name="core-k5-v1", version="1.0.0")
    activate(staged, public_root)
    monkeypatch.setenv("UKNOWLEDGE_GLOBAL_ROOT", str(public_root))

    # Production root resolution: canon is the activated root, Layer 1 is
    # <Shared>/knowledge, Layer 2 is <Vault>/Memory/Reference/knowledge.
    resolver = KnowledgeOverlayResolver()
    assert resolver.canon_root == public_root.resolve()
    assert resolver.shared_root == (shared_vault / "knowledge").resolve()
    assert resolver.shared_root == (shared_root() / "knowledge").resolve()
    assert resolver.vault_root == (
        vault / "Memory" / "Reference" / "knowledge"
    ).resolve()
    assert resolver.vault_root == (
        user_vault_root() / "Memory" / "Reference" / "knowledge"
    ).resolve()

    canon_bytes = (public_root / "survival" / "water-purification.md").read_bytes()
    assert canon_bytes == WATER_V1

    # Layer 0 only: the activated edition bytes resolve as canon.
    r0 = resolver.resolve("survival/water-purification.md")
    assert r0["found"] is True
    assert r0["effective_layer"] == 0
    assert r0["effective_layer_name"] == "canon"
    assert r0["is_overlaid"] is False
    assert r0["content"] == WATER_V1.decode("utf-8")

    # Layer 1 (Shared/community) overlays the activated canon.
    shared_file = resolver.shared_root / "survival" / "water-purification.md"
    shared_file.parent.mkdir(parents=True, exist_ok=True)
    shared_file.write_text(
        "# Water purification (Community)\n\nBoil water for 3 minutes. Community note.\n",
        encoding="utf-8",
    )
    r1 = resolver.resolve("survival/water-purification.md")
    assert r1["effective_layer"] == 1
    assert r1["effective_layer_name"] == "community"
    assert r1["is_overlaid"] is True
    assert "Community note." in r1["content"]
    assert (public_root / "survival" / "water-purification.md").read_bytes() == canon_bytes

    # Layer 2 (Vault/personal) wins over Layer 1 and Layer 0.
    vault_file = resolver.vault_root / "survival" / "water-purification.md"
    vault_file.parent.mkdir(parents=True, exist_ok=True)
    vault_file.write_text(
        "# Water purification (Personal)\n\nBoil water with my solar still. Personal note.\n",
        encoding="utf-8",
    )
    r2 = resolver.resolve("survival/water-purification.md")
    assert r2["effective_layer"] == 2
    assert r2["effective_layer_name"] == "personal"
    assert r2["is_overlaid"] is True
    assert "Personal note." in r2["content"]
    assert (public_root / "survival" / "water-purification.md").read_bytes() == canon_bytes

    # prefer_canon still returns the pristine activated bytes.
    r_canon = resolver.resolve("survival/water-purification.md", prefer_canon=True)
    assert r_canon["effective_layer"] == 0
    assert r_canon["content"] == WATER_V1.decode("utf-8")

    # Reverting Layer 2 falls back to Layer 1, then to the activated canon.
    reverted2 = resolver.revert_overlay("survival/water-purification.md", layer=2)
    assert reverted2["effective_layer"] == 1
    assert "Community note." in reverted2["content"]
    reverted1 = resolver.revert_overlay("survival/water-purification.md", layer=1)
    assert reverted1["effective_layer"] == 0
    assert reverted1["is_overlaid"] is False
    assert reverted1["content"] == WATER_V1.decode("utf-8")

    # The activated edition (and its pointer/status) is untouched throughout:
    # overlays live outside the Public export and never mutate canon.
    assert (public_root / "survival" / "water-purification.md").read_bytes() == canon_bytes
    report = status(public_root)
    assert report["verified"] is True
    assert report["active"]["edition_id"] == "core-k5-v1"
    assert not (resolver.vault_root / ACTIVE_POINTER_NAME).exists()
    assert not (resolver.shared_root / ACTIVE_POINTER_NAME).exists()


def test_k5_tampered_staged_byte_never_activates(tmp_path: Path):
    staged = _staged(tmp_path, FILES_V1, name="core-k5-v1", version="1.0.0")
    root = Path(staged["staging_root"])
    destination = tmp_path / "Public" / "global-knowledge"
    (root / "datasets" / "length-conversion.json").write_bytes(b'{"unit":"inch","to_cm":9.99}\n')

    with pytest.raises(EditionVerificationFailed, match=r"datasets/length-conversion\.json"):
        activate(root, destination)

    assert not (destination / ACTIVE_POINTER_NAME).exists()


def test_k5_refused_destinations_never_activate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    staged = _staged(tmp_path, FILES_V1, name="core-k5-v1", version="1.0.0")

    with pytest.raises(EditionDestinationRefused, match=r"the repository"):
        activate(staged, REPO_ROOT / "tmp-edition-never-written")

    vault = tmp_path / "Vault"
    vault.mkdir()
    monkeypatch.setattr(settings, "vault_root", vault)
    with pytest.raises(EditionDestinationRefused, match=r"the Vault"):
        activate(staged, vault / "knowledge")

    shared = tmp_path / "Shared"
    shared.mkdir()
    monkeypatch.setattr(settings, "shared_vault_root", shared)
    with pytest.raises(EditionDestinationRefused, match=r"the Shared Vault"):
        activate(staged, shared / "knowledge")

    canon = tmp_path / "Public" / "global-knowledge"
    canon.mkdir(parents=True)
    monkeypatch.setattr(editions, "canon_roots", lambda: [canon.resolve()])
    with pytest.raises(EditionDestinationRefused, match=r"Layer 0 canon"):
        activate(staged, canon)


def test_k5_feed_reimport_needs_ucorepub_codec():
    codec = pytest.importorskip(
        "udos_publishing.src.feed_codec",
        reason="feed re-import evidence owed by 98110 C01 (uCorePub codec absent)",
    )
    assert codec is not None  # pragma: no cover - exercised when present
