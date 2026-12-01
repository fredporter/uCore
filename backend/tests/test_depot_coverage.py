"""Depot coverage rules: artifacts, capsules, installer pins and managed lanes."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "scripts" / "depot_coverage.py"
spec = importlib.util.spec_from_file_location("depot_coverage", MODULE)
coverage_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(coverage_mod)

SHA = "a" * 64


def manifest(**entries):
    return {name: {"id": name, "kind": "tool", "version": "1.0.0", "sha256": value, "size_bytes": 1}
            for name, value in (entries or {"example": SHA}).items()}


def catalogue(titles=None, lanes=None):
    return {"titles": titles or [], "managed_lanes": lanes or []}


def title(capsule_id, status="verified", sha256=SHA):
    return {
        "id": "example",
        "editions": [{
            "id": "example-1.0.0",
            "status": status,
            "capsules": [{"id": capsule_id, "sha256": sha256}],
        }],
    }


def test_matching_artifact_and_capsule_is_clean():
    report = coverage_mod.coverage(manifest(), catalogue([title("example")]), {})

    assert report["ok"] is True
    assert report["errors"] == []


def test_artifact_without_a_capsule_is_an_error():
    report = coverage_mod.coverage(manifest(example=SHA, orphan="b" * 64), catalogue([title("example")]), {})

    assert report["ok"] is False
    assert any("orphan" in error for error in report["errors"])


def test_verified_capsule_without_an_artifact_is_an_error():
    report = coverage_mod.coverage({}, catalogue([title("absent", status="verified")]), {})

    assert report["ok"] is False
    assert any("cannot be restored offline" in error for error in report["errors"])


def test_research_capsule_without_an_artifact_is_only_a_warning():
    report = coverage_mod.coverage({}, catalogue([title("planned", status="research")]), {})

    assert report["ok"] is True
    assert any("planned" in warning for warning in report["warnings"])


def test_installer_pin_without_a_matching_artifact_is_an_error():
    report = coverage_mod.coverage(manifest(), catalogue([title("example")]), {"c" * 64: "install_thing.sh"})

    assert report["ok"] is False
    assert any("install_thing.sh" in error for error in report["errors"])


def test_installer_pin_matching_an_artifact_is_accepted():
    report = coverage_mod.coverage(manifest(), catalogue([title("example")]), {SHA: "install_thing.sh"})

    assert report["ok"] is True


def test_lane_without_digests_warns_unless_required():
    soft = coverage_mod.coverage(manifest(), catalogue([title("example")], [{"id": "ollama-models"}]), {})
    hard = coverage_mod.coverage(
        manifest(),
        catalogue([title("example")], [{"id": "toolchains", "digest_required": True}]),
        {},
    )

    assert soft["ok"] is True and any("ollama-models" in w for w in soft["warnings"])
    assert hard["ok"] is False and any("toolchains" in e for e in hard["errors"])


def test_lane_with_digests_is_silent():
    report = coverage_mod.coverage(
        manifest(),
        catalogue([title("example")], [{"id": "toolchains", "digest_required": True,
                                        "digests": {"node-22.23.1": "d" * 64}}]),
        {},
    )

    assert report["ok"] is True
    assert report["warnings"] == []


def test_installer_pins_are_read_from_shell_scripts(tmp_path: Path):
    (tmp_path / "install_thing.sh").write_text(f'EXPECTED_SHA256="{SHA}"\n', encoding="utf-8")
    (tmp_path / "install_other.sh").write_text("echo no pin here\n", encoding="utf-8")

    assert coverage_mod.installer_pins(tmp_path) == {SHA: "install_thing.sh"}


def test_capsule_index_reads_titles_editions_and_status(tmp_path: Path):
    index = coverage_mod.capsule_index(catalogue([title("example", status="research")]))

    assert index["example"]["title"] == "example"
    assert index["example"]["status"] == "research"


def test_lane_recording_manifest_ids_or_a_verification_passes():
    """Ollama reports truncated manifest ids: evidence, not a content hash."""
    report = coverage_mod.coverage(
        manifest(),
        catalogue([title("example")], [{"id": "ollama-models", "verification": "manifest-ids",
                                        "models": {"qwen3:4b": "359d7dd4bcda"}}]),
        {},
    )

    assert report["ok"] is True
    assert report["warnings"] == []


def test_tool_with_os_provider_or_optional_is_accepted():
    tools = {"git": {"provider": "os"}, "gh": {"provider": "optional"}}

    errors, warnings = coverage_mod.tool_findings(tools, manifest(), catalogue([title("example")]))

    assert errors == []
    assert warnings == []


def test_tool_naming_a_missing_depot_artifact_is_an_error():
    tools = {"nanocoder": {"provider": "depot:nanocoder"}}

    errors, _ = coverage_mod.tool_findings(tools, {}, catalogue([title("example")]))

    assert any("nanocoder" in error and "not registered" in error for error in errors)


def test_tool_naming_an_undeclared_lane_is_an_error():
    tools = {"ollama": {"provider": "lane:ollama-models"}}

    errors, _ = coverage_mod.tool_findings(tools, manifest(), catalogue([title("example")]))

    assert any("ollama-models" in error for error in errors)


def test_unclassified_tool_is_a_warning():
    errors, warnings = coverage_mod.tool_findings({"mystery": {}}, manifest(), catalogue([title("example")]))

    assert errors == []
    assert any("mystery" in warning for warning in warnings)


def test_host_tools_load_from_the_repository_config():
    tools = coverage_mod.load_host_tools(coverage_mod.DEFAULT_TOOLS)

    assert tools["node"]["provider"] == "depot:node-22.23.1-darwin-arm64"
    assert tools["git"]["provider"] == "os"
    assert tools["ollama"]["installed_version"] == "0.40.19"


def test_pinned_and_installed_versions_that_disagree_warn():
    """A rebuild would change behaviour; it must be visible, not recorded wrongly."""
    tools = {"ollama": {"provider": "os", "version": "0.40.19", "installed_version": "0.24.0"}}

    errors, warnings = coverage_mod.tool_findings(tools, manifest(), catalogue([title("example")]))

    assert errors == []
    assert any("runs 0.24.0 but is pinned at 0.40.19" in warning for warning in warnings)


def test_matching_versions_stay_quiet():
    tools = {"colima": {"provider": "os", "version": "0.10.3", "installed_version": "0.10.3"}}

    errors, warnings = coverage_mod.tool_findings(tools, manifest(), catalogue([title("example")]))

    assert errors == [] and warnings == []


def test_engine_can_be_a_host_package_that_reads_a_lane():
    """Ollama and Docker are host packages; their models and images are lane contents."""
    tools = {"ollama": {"provider": "os", "version": "0.24.0", "lane": "ollama-models"}}
    lanes = [{"id": "ollama-models", "verification": "manifest-ids", "models": {"qwen3:4b": "359d7dd4bcda"}}]

    errors, warnings = coverage_mod.tool_findings(tools, {}, catalogue([title("example")], lanes))

    assert errors == []
    assert warnings == []


def test_lane_reference_to_an_undeclared_store_is_an_error():
    tools = {"docker": {"provider": "os", "lane": "oci-images"}}

    errors, _ = coverage_mod.tool_findings(tools, {}, catalogue([title("example")]))

    assert any("oci-images" in error for error in errors)
