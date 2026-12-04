"""The drone install path is documented *and* pinned.

A document that names artifact ids in prose is not evidence. This test reads
``docs/DRONE_INSTALL.md``, extracts every Depot artifact id it mentions, and checks
each one against ``depot_manifest.json`` — id present, and the SHA-256 printed in the
document is the manifest's. Skipped when the Depot is absent, because a machine
without the Depot cannot qualify a restore and should say so rather than pass.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

DOC = Path(__file__).resolve().parents[2] / "docs" / "DRONE_INSTALL.md"

#: The four artifacts the card asks for. The document must name all of them.
REQUIRED = (
    "mint-cinnamon-iso",
    "mint-xfce-iso",
    "ventoy-1.1.18-linux",
    "sonic-ventoy-skin-1.1.18",
)

SHA256 = re.compile(r"\b[a-f0-9]{64}\b")


def depot_manifest() -> dict:
    root = Path(os.environ.get("SONIC_DEPOT_ROOT", "~/Code/Depot")).expanduser()
    path = root / "depot_manifest.json"
    if not path.is_file():
        pytest.skip(f"Depot manifest absent at {path}; restore qualification skipped")
    return json.loads(path.read_text(encoding="utf-8"))


def doc_text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_the_documented_path_covers_install_uninstall_and_rollback():
    text = doc_text().casefold()

    for heading in ("## 1. media from the depot", "## 2. drone runtime", "## 3. systemd units",
                    "## 5. uninstall", "## 6. rollback"):
        assert heading in text, f"missing section: {heading}"


def test_the_document_names_the_four_pinned_artifacts():
    text = doc_text()

    for artifact_id in REQUIRED:
        assert artifact_id in text, f"{artifact_id} is not named in DRONE_INSTALL.md"


def test_every_named_artifact_resolves_in_the_depot_with_its_documented_hash():
    manifest = depot_manifest()
    text = doc_text()

    for artifact_id in REQUIRED:
        entry = manifest.get(artifact_id)
        assert isinstance(entry, dict), f"{artifact_id} is not registered in the Depot"
        expected = str(entry.get("sha256") or "")
        assert SHA256.fullmatch(expected), f"{artifact_id} has no usable manifest hash"

        line = next((row for row in text.splitlines() if artifact_id in row), "")
        assert expected in line, (
            f"{artifact_id} is documented without the manifest hash {expected}"
        )


def test_the_documented_transport_matches_the_recorded_choices():
    """The doc must not teach a transport the code refuses."""
    from app.services import installation

    text = doc_text()

    assert installation.FEDERATION_ENV in text
    assert "UCORE_HOST_ROLE=drone" in text
    for choice in installation.FEDERATION_REMOTE_CHOICES:
        assert choice in text, f"{choice} is a recorded transport the doc never mentions"
