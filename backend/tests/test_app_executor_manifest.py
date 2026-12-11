"""A02/C05 manifest ``execution`` block: accept/reject matrix (S1).

The block is the only contract the isolated executor runs under, so these
tests pin every refusal by field path: a tag-only image, a writable input, a
duplicate mount, an over-ceiling limit, and a block on a skill/model/
discovered entry are all refused before any process could start.
"""

from __future__ import annotations

import pytest

from app.services.app_catalogue.manifest import (
    EXECUTION_LIMIT_CEILINGS,
    AppCatalogueError,
    validate_entry,
)

DIGEST = "a" * 64


def _execution(**overrides: object) -> dict:
    block: dict = {
        "kind": "container",
        "image": f"example.test/demo@sha256:{DIGEST}",
        "entrypoint": ["/usr/bin/demo", "--run"],
        "mounts": [
            {"name": "input", "kind": "input", "target": "/data/in", "access": "ro"},
            {"name": "output", "kind": "output", "target": "/data/out", "access": "rw"},
        ],
        "network": "none",
        "credentials": ["DEMO_TOKEN"],
        "limits": {"cpus": 1, "memory_bytes": 512 * 1024**2, "timeout_seconds": 120},
    }
    block.update(overrides)
    return block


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
        "requirements": {"host_tools": ["docker"], "runtime": "native-binary", "disk_bytes": 1024},
        "conflicts_with": [],
        "execution": _execution(),
    }
    entry.update(overrides)
    return entry


def _skill_entry(**overrides: object) -> dict:
    entry = _entry(
        id="skill-demo",
        type="skill",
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


def _model_entry(**overrides: object) -> dict:
    entry = _entry(
        id="demo-model",
        type="model",
        release={
            "source": "ollama",
            "version": None,
            "signature": None,
            "model_ref": "demo:1b",
            "expected_digest": "b" * 64,
        },
        requirements={"host_tools": ["ollama"], "runtime": "native-binary", "disk_bytes": 1},
    )
    entry.update(overrides)
    return entry


def _refusal(entry: dict, prefix: str) -> str:
    with pytest.raises(AppCatalogueError) as excinfo:
        validate_entry(entry)
    message = str(excinfo.value)
    assert message.startswith(prefix), message
    return message


def test_valid_execution_block_normalizes_with_defaults():
    validated = validate_entry(_entry())
    block = validated["execution"]
    assert block["kind"] == "container"
    assert block["image"] == f"example.test/demo@sha256:{DIGEST}"
    assert block["entrypoint"] == ["/usr/bin/demo", "--run"]
    assert block["network"] == "none"
    assert block["credentials"] == ["DEMO_TOKEN"]
    assert block["limits"]["cpus"] == 1
    assert block["limits"]["memory_bytes"] == 512 * 1024**2
    assert block["limits"]["timeout_seconds"] == 120
    assert block["limits"]["pids"] == 128
    assert block["limits"]["output_bytes"] == 256 * 1024**2
    assert block["limits"]["log_bytes"] == 4 * 1024**2
    assert [m["name"] for m in block["mounts"]] == ["input", "output"]


def test_minimal_execution_block_defaults_network_none():
    validated = validate_entry(_entry(execution={
        "kind": "container",
        "image": f"example.test/demo@sha256:{DIGEST}",
        "entrypoint": ["/usr/bin/demo"],
    }))
    block = validated["execution"]
    assert block["network"] == "none"
    assert block["mounts"] == [] and block["credentials"] == []
    assert block["limits"]["timeout_seconds"] == 600


def test_entry_without_execution_block_still_validates():
    entry = _entry()


def test_tag_only_and_latest_images_are_refused():
    for image in ("example.test/demo:latest", "example.test/demo:1.0.0", "demo", "demo@sha256:nothex"):
        _refusal(_entry(execution=_execution(image=image)), "entry.execution.image: ")


def test_unknown_execution_kind_is_refused():
    _refusal(_entry(execution=_execution(kind="host-process")), "entry.execution.kind: ")


def test_shell_string_entrypoint_is_refused():
    message = _refusal(
        _entry(execution=_execution(entrypoint="/usr/bin/demo --run")),
        "entry.execution.entrypoint: ",
    )
    assert "argv" in message


def test_relative_entrypoint_is_refused():
    _refusal(
        _entry(execution=_execution(entrypoint=["demo", "--run"])),
        "entry.execution.entrypoint[0]: ",
    )


def test_empty_entrypoint_is_refused():
    _refusal(_entry(execution=_execution(entrypoint=[])), "entry.execution.entrypoint: ")


def test_writable_input_mount_is_refused():
    mounts = [{"name": "input", "kind": "input", "target": "/data/in", "access": "rw"}]
    _refusal(_entry(execution=_execution(mounts=mounts)), "entry.execution.mounts[0].access: ")


def test_readonly_output_mount_is_refused():
    mounts = [{"name": "output", "kind": "output", "target": "/data/out", "access": "ro"}]
    _refusal(_entry(execution=_execution(mounts=mounts)), "entry.execution.mounts[0].access: ")


def test_duplicate_mount_name_and_target_are_refused():
    dup_name = [
        {"name": "data", "kind": "input", "target": "/data/in", "access": "ro"},
        {"name": "data", "kind": "output", "target": "/data/out", "access": "rw"},
    ]
    _refusal(_entry(execution=_execution(mounts=dup_name)), "entry.execution.mounts[1].name: ")
    dup_target = [
        {"name": "a", "kind": "input", "target": "/data/in", "access": "ro"},
        {"name": "b", "kind": "output", "target": "/data/in", "access": "rw"},
    ]
    _refusal(_entry(execution=_execution(mounts=dup_target)), "entry.execution.mounts[1].target: ")


def test_mount_target_escape_is_refused():
    for target in ("/data/../etc", "relative/path", "/", "/data//in"):
        mounts = [{"name": "input", "kind": "input", "target": target, "access": "ro"}]
        _refusal(_entry(execution=_execution(mounts=mounts)), "entry.execution.mounts[0].target: ")


def test_validated_block_is_idempotent():
    once = validate_entry(_entry())
    twice = validate_entry(once)
    assert twice["execution"] == once["execution"]


def test_entry_without_execution_block_validates_cleanly():
    entry = _entry()
    del entry["execution"]
    assert "execution" not in validate_entry(entry)


def test_unknown_mount_and_block_keys_are_refused():
    mounts = [{"name": "input", "kind": "input", "target": "/data/in", "access": "ro", "host": "/"}]
    _refusal(_entry(execution=_execution(mounts=mounts)), "entry.execution.mounts[0].host: ")
    _refusal(_entry(execution=_execution(privileged=True)), "entry.execution.privileged: ")


def test_boundary_network_is_refused():
    _refusal(_entry(execution=_execution(network="bridge")), "entry.execution.network: ")
    validated = validate_entry(_entry(execution=_execution(network="loopback")))
    assert validated["execution"]["network"] == "loopback"


def test_bad_credential_names_are_refused():
    for credentials in (["DEMO-TOKEN"], ["1TOKEN"], ["has space"], ["DEMO_TOKEN", "DEMO_TOKEN"]):
        _refusal(_entry(execution=_execution(credentials=credentials)), "entry.execution.credentials[")


def test_over_ceiling_limits_are_refused_by_field():
    for key, ceiling in EXECUTION_LIMIT_CEILINGS.items():
        _refusal(_entry(execution=_execution(limits={key: ceiling + 1})), f"entry.execution.limits.{key}: ")


def test_zero_and_unknown_limits_are_refused():
    _refusal(_entry(execution=_execution(limits={"timeout_seconds": 0})), "entry.execution.limits.timeout_seconds: ")
    _refusal(_entry(execution=_execution(limits={"cpus": 0})), "entry.execution.limits.cpus: ")
    _refusal(_entry(execution=_execution(limits={"disk_bytes": 1})), "entry.execution.limits.disk_bytes: ")


def test_execution_block_on_skill_and_model_entries_is_refused():
    _refusal(_skill_entry(), "entry.execution: ")
    _refusal(_model_entry(), "entry.execution: ")


def test_execution_block_on_discovered_entry_is_refused():
    entry = _entry(review_status="discovered-unqualified", licence="unknown", reviewed_at=None)
    message = _refusal(entry, "entry.execution: ")
    assert "reviewed" in message
