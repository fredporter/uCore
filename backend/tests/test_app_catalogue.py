"""App catalogue contract tests.

The catalogue is the only place uCore learns that an application exists, so these
tests pin the refusals: a missing digest, a licence nobody reviewed, a type that is
not installable, a platform the build cannot run on, an entry that conflicts with
itself, and a declared signature that cannot be verified yet. Every message is
checked by its field path, because that is what an operator sees.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.services.app_catalogue.manifest import (
    CATALOGUE_SCHEMA,
    AppCatalogueError,
    find_entry,
    load_catalogue,
    validate_catalogue,
    validate_entry,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
COMMITTED = REPO_ROOT / "config" / "app-catalogue.json"


def _entry(**overrides: object) -> dict:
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
            "version": "1.0.0",
            "artifact": "demo-1.0.0",
            "sha256": "a" * 64,
            "bytes": 12,
            "signature": None,
        },
        "platform": {"os": ["macos"], "cpu": ["arm64"]},
        "requirements": {"host_tools": [], "runtime": "native-binary", "disk_bytes": 1024},
        "conflicts_with": [],
    }
    entry.update(overrides)
    return entry


def _catalogue(*entries: dict, **overrides: object) -> dict:
    document: dict = {
        "schema": CATALOGUE_SCHEMA,
        "schema_version": 1,
        "reviewed": "2026-12-10",
        "owner": "uCore Engineering",
        "entries": list(entries) or [_entry()],
    }
    document.update(overrides)
    return document


def _release(**overrides: object) -> dict:
    release = copy.deepcopy(_entry()["release"])
    release.update(overrides)
    return release


def test_committed_catalogue_validates_and_states_its_review_state():
    catalogue = load_catalogue(COMMITTED)

    assert catalogue["schema"] == CATALOGUE_SCHEMA
    assert catalogue["reviewed"] == "2026-12-10"
    assert [entry["id"] for entry in catalogue["entries"]][0] == "ollama"

    ollama = find_entry(catalogue, "ollama")
    assert ollama is not None
    assert ollama["review_status"] == "reviewed"
    assert ollama["release"]["source"] == "host-tool"
    assert ollama["conflicts_with"] == ["host-tool:ollama"]

    discovered = [e for e in catalogue["entries"] if e["review_status"] == "discovered-unqualified"]
    assert discovered, "the discovery rows must stay visible rather than in a second list"
    for entry in discovered:
        assert entry["release"]["source"] == "host-tool"
        assert entry["release"]["sha256"] is None
        assert entry["requirements"]["runtime"] == "undeclared"


def test_load_catalogue_reports_a_missing_file_by_name(tmp_path: Path):
    with pytest.raises(AppCatalogueError) as excinfo:
        load_catalogue(tmp_path / "absent.json")

    assert str(excinfo.value).startswith("catalogue: not found")


def test_missing_digest_is_named_by_field_path():
    entry = _entry(release=_release(sha256=None))

    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(entry)

    assert str(excinfo.value).startswith("entry.release.sha256: ")


def test_bad_licence_is_refused_for_a_reviewed_entry():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_entry(licence="GPL-3.0"))

    assert str(excinfo.value).startswith("entry.licence: ")
    assert "allow-list" in str(excinfo.value)


def test_unknown_artifact_type_is_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_entry(type="container"))

    assert str(excinfo.value).startswith("entry.type: ")


def test_platform_outside_the_closed_set_is_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_entry(platform={"os": ["windows"], "cpu": ["arm64"]}))

    assert str(excinfo.value).startswith("entry.platform.os[0]: ")


def test_cpu_outside_the_closed_set_is_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_entry(platform={"os": ["macos"], "cpu": ["riscv64"]}))

    assert str(excinfo.value).startswith("entry.platform.cpu[0]: ")


def test_an_entry_cannot_conflict_with_itself():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_entry(conflicts_with=["demo-app"]))

    assert str(excinfo.value).startswith("entry.conflicts_with[0]: ")
    assert "itself" in str(excinfo.value)


def test_a_declared_signature_is_refused_until_a_trust_root_exists():
    entry = _entry(release=_release(signature={"algorithm": "ed25519", "value": "b" * 64}))

    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(entry)

    assert str(excinfo.value).startswith("entry.release.signature: ")
    assert "trust root" in str(excinfo.value)


def test_a_digest_only_release_records_signature_null():
    normalized = validate_entry(_entry())

    assert normalized["release"]["signature"] is None
    assert normalized["release"]["sha256"] == "a" * 64


def test_empty_catalogue_is_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_catalogue(_catalogue(entries=[]))

    assert str(excinfo.value).startswith("entries: ")


def test_duplicate_ids_are_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_catalogue(_catalogue(_entry(), _entry()))

    assert str(excinfo.value).startswith("entries[1].id: ")


def test_unknown_conflict_target_is_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_catalogue(_catalogue(_entry(conflicts_with=["missing-app"])))

    assert str(excinfo.value).startswith("entries[0].conflicts_with[0]: ")


def test_a_host_tool_release_cannot_carry_a_digest():
    entry = _entry(
        release={
            "source": "host-tool",
            "host_tool": "ollama",
            "version": "0.40.19",
            "sha256": "a" * 64,
            "bytes": 1,
            "signature": None,
        }
    )

    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(entry)

    assert str(excinfo.value).startswith("entry.release.sha256: ")


def test_a_reviewed_entry_must_declare_its_runtime():
    entry = _entry(requirements={"host_tools": [], "runtime": "undeclared", "disk_bytes": 0})

    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(entry)

    assert str(excinfo.value).startswith("entry.requirements.runtime: ")


def test_a_reviewed_entry_must_record_a_review_date():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_entry(reviewed_at=None))

    assert str(excinfo.value).startswith("entry.reviewed_at: ")


def test_a_depot_release_requires_an_artifact_id():
    entry = _entry(release=_release(artifact=None))

    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(entry)

    assert str(excinfo.value).startswith("entry.release.artifact: ")


def test_validate_catalogue_is_idempotent_on_the_committed_file():
    document = json.loads(COMMITTED.read_text(encoding="utf-8"))
    once = validate_catalogue(document)
    twice = validate_catalogue(once)

    assert [entry["id"] for entry in once["entries"]] == [
        entry["id"] for entry in twice["entries"]
    ]

def _write_catalogue(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "app-catalogue.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_gate_passes_on_the_committed_catalogue():
    from scripts import check_app_catalogue as gate

    assert gate.check() == []
    assert gate.main([]) == 0


def test_gate_refuses_a_broken_temp_catalogue_by_exit_code(tmp_path: Path):
    from scripts import check_app_catalogue as gate

    broken = _catalogue(_entry(release=_release(sha256="not-a-digest")))
    path = _write_catalogue(tmp_path, broken)

    assert gate.main(["--catalogue", str(path)]) == 1
    assert any("release.sha256" in problem for problem in gate.check(path))


def test_gate_refuses_a_host_provided_tool_offered_for_installation(tmp_path: Path):
    from scripts import check_app_catalogue as gate

    entry = _entry(
        id="ollama",
        release={
            "source": "depot",
            "version": "0.40.19",
            "artifact": "ollama-0.40.19-darwin-arm64",
            "sha256": "c" * 64,
            "bytes": 64,
            "signature": None,
        },
        requirements={"host_tools": ["ollama"], "runtime": "native-binary", "disk_bytes": 64},
    )
    path = _write_catalogue(tmp_path, _catalogue(entry))

    problems = gate.check(path, depot_artifacts={"ollama-0.40.19-darwin-arm64": {"id": "x"}})

    assert any("provided by the host" in problem for problem in problems)


def test_gate_refuses_a_tool_nobody_declared(tmp_path: Path):
    from scripts import check_app_catalogue as gate

    entry = _entry(
        requirements={
            "host_tools": ["imaginary-runtime"],
            "runtime": "native-binary",
            "disk_bytes": 64,
        }
    )
    path = _write_catalogue(tmp_path, _catalogue(entry))

    problems = gate.check(path, depot_artifacts={"demo-1.0.0": {"id": "demo"}})

    assert any("not declared in config/host-tools.json" in problem for problem in problems)


def test_gate_refuses_a_depot_release_that_is_not_in_the_depot(tmp_path: Path):
    from scripts import check_app_catalogue as gate

    path = _write_catalogue(tmp_path, _catalogue(_entry()))

    problems = gate.check(path, depot_artifacts={"something-else": {"id": "other"}})

    assert any("is not in the Depot manifest" in problem for problem in problems)


def test_gate_skips_depot_resolution_when_the_depot_is_absent(tmp_path: Path, monkeypatch):
    from scripts import check_app_catalogue as gate

    monkeypatch.setattr(gate, "DEFAULT_DEPOT", tmp_path / "no-depot")
    path = _write_catalogue(tmp_path, _catalogue(_entry()))

    assert gate.check(path) == []


def test_gate_refuses_an_unreviewed_entry_that_stages_its_own_bytes(tmp_path: Path):
    from scripts import check_app_catalogue as gate

    entry = _entry(review_status="discovered-unqualified", licence="unknown", reviewed_at=None)
    path = _write_catalogue(tmp_path, _catalogue(entry))

    problems = gate.check(path, depot_artifacts={"demo-1.0.0": {"id": "demo"}})

    assert any("may not stage its own bytes" in problem for problem in problems)

