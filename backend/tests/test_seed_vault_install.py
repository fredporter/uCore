"""K11 S2: conflict-safe seed installer (preview/apply, receipt ownership).

Packages under test are synthetic manifests built in-memory (digest-pinned
like the real builder); installs land in ``tmp_path`` vaults with an
explicit receipt file, so no test touches the configured runtime home.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.services import seed_vault as sv


def _package(rows: dict[str, bytes], *, version: str = "3.1.0") -> tuple[dict, dict[str, bytes]]:
    files = [
        {
            "path": path,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "label": "seed",
        }
        for path, data in sorted(rows.items())
    ]
    core = {
        "schema": sv.PACKAGE_SCHEMA,
        "seed_id": "vault.user_vault_seed",
        "version": version,
        "licence": "CC0-1.0",
        "files": files,
    }
    manifest = {
        **core,
        "provenance": {"source": "builtin", "upstream": "uCore"},
        "digest": sv.manifest_digest(core),
        "built_at": "2026-12-11T00:00:00+00:00",
    }
    return manifest, dict(rows)


BASE = {
    "Memory/README.md": b"# Memory\n\nDurable notes.\n",
    "Sandbox/README.md": b"# Welcome\n\nStart here.\n",
}


def _setup(tmp_path):
    vault = tmp_path / "Vault"
    vault.mkdir()
    receipt_file = tmp_path / "data" / "seed_install.json"
    package, contents = _package(BASE)
    return vault, receipt_file, package, contents


def _actions(plan):
    return {row["path"]: row["action"] for row in plan["rows"]}


def test_fresh_install_then_repeat_noop(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    result = sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    assert result["created_count"] == 2
    assert (vault / "Sandbox" / "README.md").read_bytes() == BASE["Sandbox/README.md"]
    assert (vault / "Memory" / "README.md").read_bytes() == BASE["Memory/README.md"]
    assert result["receipt_written"] is True
    stored = json.loads(Path(result["receipt_path"]).read_text(encoding="utf-8"))
    entry = stored[str(vault.resolve())]
    assert entry["schema"] == "ucore-seed-install/1"
    assert entry["seed_id"] == "vault.user_vault_seed"
    assert entry["version"] == "3.1.0"
    assert {row["path"]: row["sha256"] for row in entry["files"]} == {
        path: hashlib.sha256(data).hexdigest() for path, data in BASE.items()
    }

    again = sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    assert again["created_count"] == 0
    assert again["upgraded_count"] == 0
    assert again["counts"]["unchanged"] == 2


def test_edited_file_survives_upgrade_attempt(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    readme = vault / "Sandbox" / "README.md"
    readme.write_text("My drafts\n", encoding="utf-8")

    bumped_rows = dict(BASE)
    bumped_rows["Sandbox/README.md"] = b"# Welcome\n\nNew version text.\n"
    bumped_rows["Memory/README.md"] = b"# Memory\n\nNew version text.\n"
    bumped, bumped_contents = _package(bumped_rows, version="3.2.0")
    receipt = sv.load_receipt(vault, receipt_file)
    plan = sv.plan_install(vault, bumped, receipt=receipt)
    actions = _actions(plan)
    assert actions["Sandbox/README.md"] == "conflict"
    assert actions["Memory/README.md"] == "upgrade"

    result = sv.apply_install(vault, bumped, bumped_contents, receipt_file=receipt_file)
    assert result["upgraded_count"] == 1
    assert readme.read_text(encoding="utf-8") == "My drafts\n"
    assert (vault / "Memory" / "README.md").read_bytes() == bumped_rows["Memory/README.md"]
    # The conflicted file keeps its old receipt sha, so it stays a conflict.
    merged = sv.load_receipt(vault, receipt_file)
    by_path = {row["path"]: row["sha256"] for row in merged["files"]}
    assert by_path["Sandbox/README.md"] == hashlib.sha256(BASE["Sandbox/README.md"]).hexdigest()
    assert by_path["Memory/README.md"] == hashlib.sha256(bumped_rows["Memory/README.md"]).hexdigest()


def test_receipt_deletion_fails_safe(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    (vault / "Sandbox" / "README.md").write_text("My drafts\n", encoding="utf-8")
    receipt_file.unlink()

    plan = sv.plan_install(vault, package, receipt=None)
    assert _actions(plan)["Sandbox/README.md"] == "conflict"
    assert _actions(plan)["Memory/README.md"] == "unchanged"
    result = sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    assert result["created_count"] == 0
    assert (vault / "Sandbox" / "README.md").read_text(encoding="utf-8") == "My drafts\n"


def test_case_variant_parent_is_foreign(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    (vault / "sandbox").mkdir()
    (vault / "sandbox" / "README.md").write_text("user file\n", encoding="utf-8")
    plan = sv.plan_install(vault, package)
    actions = _actions(plan)
    assert actions["Sandbox/README.md"] == "foreign"
    assert actions["Memory/README.md"] == "create"
    result = sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    assert result["created_count"] == 1
    assert (vault / "sandbox" / "README.md").read_text(encoding="utf-8") == "user file\n"
    # Case-insensitive filesystems resolve "Sandbox" to the user's folder;
    # the invariant is that no second, exact-case tree was created.
    # Sets, not lists: directory iteration order is filesystem-defined
    # (APFS creation order locally, arbitrary order on Linux CI).
    assert {entry.name for entry in vault.iterdir()} == {"Memory", "sandbox"}


def test_symlink_parent_is_foreign(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (vault / "Sandbox").symlink_to(outside, target_is_directory=True)
    plan = sv.plan_install(vault, package)
    assert _actions(plan)["Sandbox/README.md"] == "foreign"
    result = sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    assert result["created_count"] == 1
    assert not (outside / "README.md").exists()


def test_downgrade_refused(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    receipt = sv.load_receipt(vault, receipt_file)
    older, older_contents = _package(BASE, version="3.0.0")
    with pytest.raises(sv.SeedRefused, match="Downgrade refused"):
        sv.plan_install(vault, older, receipt=receipt)
    with pytest.raises(sv.SeedRefused, match="Downgrade refused"):
        sv.apply_install(vault, older, older_contents, receipt_file=receipt_file)


def test_foreign_receipt_seed_refused(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    receipt = {
        "schema": sv.RECEIPT_SCHEMA,
        "seed_id": "vault.someone_elses_seed",
        "version": "1.0.0",
        "files": [],
    }
    with pytest.raises(sv.SeedRefused, match="different seed"):
        sv.plan_install(vault, package, receipt=receipt)


def test_tampered_receipt_fails_safe(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    receipt = sv.load_receipt(vault, receipt_file)
    for entry in receipt["files"]:
        entry["sha256"] = "0" * 64
    receipt_file.write_text(json.dumps({str(vault.resolve()): receipt}), encoding="utf-8")

    bumped_rows = dict(BASE)
    bumped_rows["Sandbox/README.md"] = b"# Welcome\n\nNew version text.\n"
    bumped, _ = _package(bumped_rows, version="3.2.0")
    plan = sv.plan_install(vault, bumped, receipt=sv.load_receipt(vault, receipt_file))
    assert _actions(plan)["Sandbox/README.md"] == "conflict"


def test_identical_handwritten_file_is_unchanged_then_receipted(tmp_path):
    vault, receipt_file, package, contents = _setup(tmp_path)
    (vault / "Sandbox").mkdir()
    # Identical bytes to the seed: unchanged by content, receipt-less.
    (vault / "Sandbox" / "README.md").write_bytes(BASE["Sandbox/README.md"])
    plan = sv.plan_install(vault, package)
    assert _actions(plan)["Sandbox/README.md"] == "unchanged"
    result = sv.apply_install(vault, package, contents, receipt_file=receipt_file)
    assert result["created_count"] == 1  # only Memory is created
    # First real install records ownership even for the unchanged file.
    receipt = sv.load_receipt(vault, receipt_file)
    assert receipt is not None
    assert {row["path"] for row in receipt["files"]} == set(BASE)
