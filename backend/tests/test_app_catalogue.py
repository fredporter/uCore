"""App catalogue contract tests.

The catalogue is the only place uCore learns that an application exists, so these
tests pin the refusals: a missing digest, a licence nobody reviewed, a type that is
not installable, a platform the build cannot run on, an entry that conflicts with
itself, and a declared signature that cannot be verified yet. Every message is
checked by its field path, because that is what an operator sees.
"""

from __future__ import annotations

import copy
import hashlib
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
from app.services.app_catalogue.resolver import evaluate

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


def _model_entry(**overrides: object) -> dict:
    entry = _entry(
        id="demo-model",
        name="Demo Model",
        type="model",
        licence="Apache-2.0",
        release={
            "source": "ollama",
            "version": None,
            "signature": None,
            "model_ref": "demo:1b",
            "expected_digest": "b" * 64,
        },
        requirements={
            "host_tools": ["ollama"],
            "runtime": "native-binary",
            "disk_bytes": 600_000_000,
            "memory_bytes": 2_000_000_000,
        },
    )
    entry.update(overrides)
    return entry


def test_model_entry_validates_and_resolves_against_ollama(sandbox_home: Path):
    entry = _model_entry()
    validated = validate_entry(entry)
    assert validated["release"]["model_ref"] == "demo:1b"
    assert validated["requirements"]["memory_bytes"] == 2_000_000_000

    # Pin platform and host-tool presence like neighbouring resolver tests:
    # the entry declares macos/arm64, so the host default must not leak in.
    host = {"which": lambda name: "/opt/homebrew/bin/ollama", "platform_prefix": ("macos", "arm64")}

    ready = evaluate(entry, installed_models=[{"name": "demo:1b", "digest": "b" * 64}], **host)
    assert ready["state"] == "ready" and ready["installable"] is False

    mismatch = evaluate(entry, installed_models=[{"name": "demo:1b", "digest": "c" * 64}], **host)
    assert mismatch["state"] == "available"
    assert any(item["kind"] == "digest" for item in mismatch["blocking"])

    absent = evaluate(entry, installed_models=[], **host)
    assert absent["state"] == "available"

    # No installed-model evidence is Ollama's absence; pin the platform so
    # the macos/arm64 declaration does not mask it with ``unavailable``.
    no_ollama = evaluate(
        entry, installed_models=None, platform_prefix=("macos", "arm64")
    )
    assert no_ollama["state"] == "missing-runtime"


def test_model_entry_bad_ref_and_bad_memory_are_refused():
    bad = _model_entry(release={
        "source": "ollama", "version": None, "signature": None,
        "model_ref": "https://example.test/demo:1b", "expected_digest": "b" * 64,
    })
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(bad)
    assert str(excinfo.value).startswith("entry.release.model_ref: ")

    bad_memory = _model_entry(requirements={
        "host_tools": ["ollama"], "runtime": "native-binary",
        "disk_bytes": 1, "memory_bytes": -1,
    })
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(bad_memory)
    assert str(excinfo.value).startswith("entry.requirements.memory_bytes: ")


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

@pytest.fixture
def sandbox_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point mutable application state at the sandbox so detection reads nothing real."""
    from app.core.settings import settings

    home = tmp_path / "udos_home"
    monkeypatch.setattr(settings, "udos_home", home)
    return home


def _ollama() -> dict:
    entry = find_entry(load_catalogue(), "ollama")
    assert entry is not None
    return entry


def _depot_entry(tmp_path: Path, data: bytes = b"demo payload\n") -> tuple[dict, Path]:
    depot = tmp_path / "depot"
    (depot / "artifacts").mkdir(parents=True, exist_ok=True)
    (depot / "artifacts" / "demo-1.0.0.tar.gz").write_bytes(data)
    entry = _entry(
        release={
            "source": "depot",
            "version": "1.0.0",
            "artifact": "demo-1.0.0",
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "signature": None,
        },
        requirements={
            "host_tools": [],
            "runtime": "native-binary",
            "disk_bytes": len(data),
        },
    )
    return entry, depot


def test_ollama_already_on_the_host_is_provided_by_host(sandbox_home: Path):
    result = evaluate(
        _ollama(),
        which=lambda name: "/opt/homebrew/bin/ollama" if name == "ollama" else None,
        platform_prefix=("macos", "arm64"),
    )

    assert result["state"] == "provided-by-host"
    assert result["installable"] is False
    assert result["blocking"] == []
    assert result["detection"]["host_tools"]["ollama"]["present"] is True
    assert result["detection"]["host_tools"]["ollama"]["provider"].startswith("depot:")


def test_ollama_absent_is_missing_runtime_naming_the_tool(sandbox_home: Path):
    result = evaluate(_ollama(), which=lambda name: None, platform_prefix=("macos", "arm64"))

    assert result["state"] == "missing-runtime"
    assert result["installable"] is False
    assert any("ollama" in item["detail"] for item in result["blocking"])
    assert [item["kind"] for item in result["blocking"]] == ["runtime"]


def test_the_wrong_platform_is_unavailable(sandbox_home: Path):
    result = evaluate(
        _ollama(),
        which=lambda name: "/opt/homebrew/bin/ollama",
        platform_prefix=("linux", "x86_64"),
    )

    assert result["state"] == "unavailable"
    assert result["installable"] is False
    assert "platform" in [item["kind"] for item in result["blocking"]]


def test_a_short_disk_blocks_the_offer_from_a_fake_probe(sandbox_home: Path, tmp_path: Path):
    from app.services.storage_admission import StorageAdmission

    entry, _ = _depot_entry(tmp_path, b"x" * 4096)
    admission = StorageAdmission(probe=lambda path: (100, 10))

    result = evaluate(
        entry,
        which=lambda name: None,
        platform_prefix=("macos", "arm64"),
        admission=admission,
    )

    assert "disk" in [item["kind"] for item in result["blocking"]]
    assert result["state"] == "unavailable"
    assert result["installable"] is False


def test_a_reviewed_depot_entry_is_available_and_installable(sandbox_home: Path, tmp_path: Path):
    entry, _ = _depot_entry(tmp_path)

    result = evaluate(entry, which=lambda name: None, platform_prefix=("macos", "arm64"))

    assert result["state"] == "available"
    assert result["installable"] is True
    assert result["blocking"] == []


def test_an_installed_entry_is_ready_and_is_not_offered_again(
    sandbox_home: Path, tmp_path: Path
):
    from app.services.app_catalogue import installer

    entry, depot = _depot_entry(tmp_path)
    installer.install(entry, depot_root=depot)

    result = evaluate(entry, which=lambda name: None, platform_prefix=("macos", "arm64"))

    assert result["state"] == "ready"
    assert result["installable"] is False
    assert result["detection"]["installed"]["version"] == "1.0.0"


def test_a_discovered_row_is_never_installable(sandbox_home: Path):
    discovered = find_entry(load_catalogue(), "groovebox")
    assert discovered is not None

    result = evaluate(discovered, which=lambda name: None, platform_prefix=("macos", "arm64"))

    assert result["installable"] is False
    assert result["state"] in {"provided-by-host", "missing-runtime"}



def _skill_entry(**overrides: object) -> dict:
    entry = _entry(
        id="skill-demo",
        name="Demo Skill",
        type="skill",
        licence="Apache-2.0",
        release={
            "source": "host-tool",
            "host_path": "~/Code/uCore/backend/app/skills",
            "version": "1.0.0",
            "signature": None,
        },
        requirements={"host_tools": [], "runtime": "python-package", "disk_bytes": 0},
    )
    entry["skill"] = {
        "skill_id": "summarise_excerpt",
        "requires": {"extensions": [], "apps": [], "capabilities": []},
        "uninstall_effects": "Disabling hides this builtin skill from the run paths.",
    }
    entry.update(overrides)
    return entry


def test_skill_entry_validates_and_resolves_provided_by_host(sandbox_home: Path):
    validated = validate_entry(_skill_entry())
    assert validated["skill"]["skill_id"] == "summarise_excerpt"

    result = evaluate(
        _skill_entry(), which=lambda name: None, platform_prefix=("macos", "arm64")
    )
    assert result["state"] == "provided-by-host"
    assert result["installable"] is False
    assert result["detection"]["skill"]["present"] is True
    assert result["detection"]["skill"]["enabled"] is True


def test_skill_entry_with_unknown_skill_id_blocks_as_dependency(sandbox_home: Path):
    entry = _skill_entry()
    entry["skill"]["skill_id"] = "no_such_skill"

    result = evaluate(entry, which=lambda name: None, platform_prefix=("macos", "arm64"))

    assert result["state"] == "missing-runtime"
    assert any(item["kind"] == "dependency" for item in result["blocking"])


def test_skill_block_on_non_skill_and_bad_licence_are_refused():
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_skill_entry(type="application"))
    assert str(excinfo.value).startswith("entry.skill: ")

    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(_skill_entry(licence="GPL-3.0"))
    assert str(excinfo.value).startswith("entry.licence: ")


def test_gate_refuses_unknown_skill_id_and_version_drift(tmp_path: Path):
    from scripts import check_app_catalogue as gate

    entry = _skill_entry()
    entry["skill"]["skill_id"] = "no_such_skill"
    path = _write_catalogue(tmp_path, _catalogue(entry))
    assert any("not in the skills registry" in p for p in gate.check(path))

    drifted = _skill_entry()
    drifted["release"]["version"] = "9.9.9"
    path = _write_catalogue(tmp_path, _catalogue(drifted))
    assert any("disagrees with the skills registry" in p for p in gate.check(path))


def test_skill_install_refused_with_a02_reason_and_nothing_written(
    sandbox_home: Path, tmp_path: Path
):
    from app.services.app_catalogue import installer

    entry = _skill_entry()
    with pytest.raises(installer.AppInstallError) as excinfo:
        installer.install(entry, depot_root=tmp_path / "depot")

    assert "A02" in str(excinfo.value)
    assert not (sandbox_home / "apps" / "skill-demo").exists()


def test_every_committed_skill_entry_publishes_a_registry_skill():
    catalogue = load_catalogue(COMMITTED)
    skill_entries = [e for e in catalogue["entries"] if e["type"] == "skill"]

    # 38 A06 entries + 5 K10 curation stage skills (skill-curate_*).
    assert len(skill_entries) == 43  # every non-developer-lane builtin skill
    for entry in skill_entries:
        assert entry["release"]["source"] == "host-tool"
        assert entry["skill"]["skill_id"]
