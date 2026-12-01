"""Ollama health: missing models and dead services are reported, not assumed."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("ollama_health", SCRIPTS / "ollama_health.py")
health = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(health)


def test_present_models_satisfy_the_pins():
    verdict = health.evaluate(["mistral:7b", "qwen3:4b"], ["mistral:7b", "qwen3:4b"])

    assert verdict["missing"] == []
    assert verdict["problems"] == []


def test_a_missing_model_is_named():
    verdict = health.evaluate(["mistral:7b"], ["mistral:7b", "qwen3:4b"])

    assert verdict["missing"] == ["qwen3:4b"]
    assert "qwen3:4b" in verdict["problems"][0]


def test_extra_models_are_not_a_problem():
    """A host may carry models the catalogue does not pin; that is allowed."""
    verdict = health.evaluate(["mistral:7b", "codellama:7b", "custom:latest"], ["mistral:7b"])

    assert verdict["problems"] == []


def test_pins_come_from_the_catalogue_lane():
    if not health.CATALOGUE.is_file():
        import pytest

        pytest.skip("global-knowledge is not present")

    models = health.pinned_models()

    assert models
    assert all(":" in name for name in models)


def test_health_state_file_is_read_when_it_makes_sense(tmp_path, monkeypatch):
    state = tmp_path / "health.json"
    monkeypatch.setattr(health, "STATE", state)
    assert health.previous_state() == {}

    state.write_text(json.dumps({"models": {"present": ["mistral:7b"]}}), encoding="utf-8")

    assert health.previous_state()["models"]["present"] == ["mistral:7b"]


def test_a_corrupt_state_file_does_not_crash_the_monitor(tmp_path, monkeypatch):
    state = tmp_path / "health.json"
    state.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(health, "STATE", state)

    assert health.previous_state() == {}
