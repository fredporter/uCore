"""Bindings: catalogue-backed, evidence-computed, and honest about unobserved records."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("device_bind", SCRIPTS / "device_bind.py")
bind_mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(bind_mod)

import device_capabilities as cap  # noqa: E402


def catalogue():
    """A miniature catalogue with both triple placements and one triple-less artifact."""
    return {"titles": [
        {"id": "node", "editions": [{
            "id": "node-22.23.1", "media_policy": "bundled",
            "capsules": [{
                "id": "node-22.23.1-darwin-arm64", "kind": "package",
                "version": "22.23.1", "sha256": "aa",
            }],
        }]},
        {"id": "cronova", "editions": [{
            "id": "cronova-0.5.0-darwin-arm64", "media_policy": "bundled",
            "capsules": [{
                "id": "cronova-v0.5.0-darwin-arm64", "kind": "tool",
                "version": "0.5.0", "sha256": "bb",
            }],
        }]},
        {"id": "linuxmint", "editions": [{
            "id": "linuxmint-cinnamon-full", "media_policy": "bundled",
            "capsules": [{"id": "mint-cinnamon-iso", "kind": "iso", "sha256": "cc"}],
        }]},
        {"id": "ollama", "editions": [{
            "id": "ollama-0.40.19", "media_policy": "bundled",
            "capsules": [{
                "id": "ollama-0.40.19-darwin-arm64", "kind": "package", "sha256": "dd",
            }],
        }]},
    ]}


def record(**overrides):
    base = {
        "id": "macbook-air",
        "class": "laptop",
        "vendor": "Apple",
        "model": "MacBook Air (Mac14,15)",
        "mesh": {"kind": "owned", "why": "captured"},
        "platform": {"os": "darwin", "arch": "arm64"},
        "support": {},
        "bindings": [],
        "verification": {"level": "observed", "evidence": {"kind": "observed"}},
    }
    base.update(overrides)
    return base


def dataset(records):
    return {"schema": cap.SCHEMA, "records": records}


def test_a_triple_in_the_capsule_id_is_matched():
    """Most titles carry the triple on the capsule; the edition is bare."""
    found = bind_mod.platform_artifacts(record(), bind_mod.catalogue_index(catalogue()))

    assert "node-22.23.1-darwin-arm64" in [item["artifact"] for item in found]


def test_a_triple_in_the_edition_id_is_matched():
    """Cronova carries the triple on the edition instead; matching one field misses it."""
    found = bind_mod.platform_artifacts(record(), bind_mod.catalogue_index(catalogue()))

    assert "cronova-v0.5.0-darwin-arm64" in [item["artifact"] for item in found]


def test_every_matching_artifact_is_found():
    """The bug this guards: matching one field bound 1 of 3 and looked plausible."""
    found = bind_mod.platform_artifacts(record(), bind_mod.catalogue_index(catalogue()))

    assert len(found) == 3


def test_an_artifact_without_a_triple_is_never_bound():
    """The catalogue makes no platform claim for an x86 ISO, so neither do we."""
    found = bind_mod.platform_artifacts(record(), bind_mod.catalogue_index(catalogue()))

    assert "mint-cinnamon-iso" not in [item["artifact"] for item in found]


def test_an_unobserved_record_binds_nothing():
    """No observed platform means no claim to make: the honest outcome is empty."""
    unobserved = record(
        platform={}, verification={"level": "unverified", "evidence": {"kind": "spec"}}
    )

    assert bind_mod.platform_artifacts(unobserved, bind_mod.catalogue_index(catalogue())) == []


def test_a_different_platform_binds_nothing():
    x86 = record(platform={"os": "linux", "arch": "x86_64"})

    assert bind_mod.platform_artifacts(x86, bind_mod.catalogue_index(catalogue())) == []


def test_bindings_are_public_pins_with_the_catalogue_licence():
    found = bind_mod.platform_artifacts(record(), bind_mod.catalogue_index(catalogue()))

    assert {item["pin"] for item in found} == {"public"}
    assert {item["licence"] for item in found} == {"bundled"}


def test_binding_twice_is_a_no_op():
    target = record()
    index = bind_mod.catalogue_index(catalogue())
    found = bind_mod.platform_artifacts(target, index)

    for binding in found:
        assert bind_mod.bind(target, binding) is True
    for binding in found:
        assert bind_mod.bind(target, binding) is False
    assert len(target["bindings"]) == len(found)


def test_bindings_are_sorted_for_a_stable_diff():
    target = record()
    index = bind_mod.catalogue_index(catalogue())

    for binding in reversed(bind_mod.platform_artifacts(target, index)):
        bind_mod.bind(target, binding)

    artifacts = [item["artifact"] for item in target["bindings"]]
    assert artifacts == sorted(artifacts)


def test_a_binding_to_an_unknown_artifact_fails_validation():
    """The Depot cannot restore what the catalogue does not describe."""
    target = record(bindings=[{"artifact": "invented-darwin-arm64", "pin": "public"}])

    problems = cap.validate(dataset([target]), catalogue=bind_mod.catalogue_index(catalogue()))

    assert any("not in the distribution catalogue" in problem for problem in problems)


def test_a_binding_that_agrees_with_the_catalogue_passes():
    index = bind_mod.catalogue_index(catalogue())
    target = record()
    for binding in bind_mod.platform_artifacts(target, index):
        bind_mod.bind(target, binding)

    assert cap.validate(dataset([target]), catalogue=index) == []


def test_the_real_catalogue_and_dataset_agree():
    dataset_path = Path(
        "~/Code/global-knowledge/datasets/device-capabilities.json"
    ).expanduser()
    catalogue_path = Path(
        "~/Code/global-knowledge/datasets/distribution_catalogue.json"
    ).expanduser()
    if not dataset_path.is_file() or not catalogue_path.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")

    index = bind_mod.catalogue_index(json.loads(catalogue_path.read_text(encoding="utf-8")))
    problems = cap.validate(json.loads(dataset_path.read_text(encoding="utf-8")), catalogue=index)

    assert problems == []

