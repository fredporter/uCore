"""Tests for the model library manager: planning, ranking, locking, catalogue sync.

The manager deletes things, so its plan is tested harder than its happy path: a plan that
expires the model the policy names, or one that dumps a model it has no evidence about,
would cost a re-download and a trust.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

MANAGER = Path(__file__).resolve().parents[2] / "scripts" / "ollama_models.py"
GB = 1024 ** 3


@pytest.fixture()
def manager(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("ollama_models_test", MANAGER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setattr(module, "RUNTIME", runtime)
    monkeypatch.setattr(module, "USAGE_FILE", runtime / "usage.json")
    monkeypatch.setattr(module, "RANKING_FILE", runtime / "ranking.json")
    monkeypatch.setattr(module, "LOCK_FILE", runtime / "manager.lock")
    monkeypatch.setattr(module, "RECEIPTS", tmp_path / "receipts")
    policy_file = tmp_path / "policy.json"
    monkeypatch.setattr(module, "POLICY_FILE", policy_file)
    return module


def write_policy(manager, **ollama):
    body = {"ollama": {
        "min_free_disk_gb": 20, "max_library_gb": 60, "expire_after_days": 30,
        "keep": ["mistral:7b"], **ollama,
    }}
    manager.POLICY_FILE.write_text(json.dumps(body), encoding="utf-8")


def installed(*rows):
    return [{"name": name, "size": size, "digest": digest}
            for name, size, digest in rows]



def test_plan_keeps_pinned_model_and_expires_only_with_evidence(manager, monkeypatch):
    write_policy(manager)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"),
        ("old:7b", 3 * GB, "bbb"),
        ("unknown:1b", 1 * GB, "ccc"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2020-01-01T00:00:00Z", "calls": 1},
        "old:7b": {"last_used": "2020-01-01T00:00:00Z", "calls": 1},
    }}), encoding="utf-8")

    result = manager.plan()

    assert result["keep"] == ["mistral:7b", "unknown:1b"]
    assert [row["name"] for row in result["expire"]] == ["old:7b"]
    # No evidence is not evidence of staleness: an unused model is a candidate.
    assert result["never_used"] == ["unknown:1b"]


def test_plan_expires_least_recently_used_when_over_budget(manager, monkeypatch):
    write_policy(manager, max_library_gb=5)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 2 * GB, "aaa"),
        ("big:70b", 20 * GB, "bbb"),
        ("small:1b", 1 * GB, "ccc"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "big:70b": {"last_used": "2026-11-01T00:00:00Z"},
        "small:1b": {"last_used": "2026-11-29T00:00:00Z"},
    }}), encoding="utf-8")

    result = manager.plan()

    assert result["over_budget"] is True
    assert "big:70b" in [row["name"] for row in result["expire"]]
    assert "mistral:7b" in result["keep"]  # pinned wins over recency


def test_plan_trims_below_disk_floor(manager, monkeypatch):
    write_policy(manager, max_library_gb=1000, min_free_disk_gb=30)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 2 * GB, "aaa"),
        ("filler:7b", 40 * GB, "bbb"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 5.0)
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "filler:7b": {"last_used": "2026-11-02T00:00:00Z"},
    }}), encoding="utf-8")

    result = manager.plan()

    assert result["low_disk"] is True
    assert [row["name"] for row in result["expire"]] == ["filler:7b"]
    assert "free disk below floor" in result["expire"][0]["why"]



def test_prune_without_apply_reports_and_writes_no_receipt(manager, monkeypatch):
    write_policy(manager)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("old:7b", 3 * GB, "bbb"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "old:7b": {"last_used": "2020-01-01T00:00:00Z"},
    }}), encoding="utf-8")

    result = manager.prune(apply=False)

    assert result["applied"] is False
    assert result["removed"][0]["removed"] is False
    assert result["removed"][0]["why"].startswith("unused for more than")
    assert not manager.RECEIPTS.exists()


def _evaluated(manager, *names):
    manager.RANKING_FILE.write_text(json.dumps({
        "schema": "udos.ollama.ranking/1", "at": "2026-11-30T00:00:00Z",
        "order": list(names),
        "runs": [{"model": name, "ok": True} for name in names],
    }), encoding="utf-8")


def test_prune_is_evaluation_gated_and_blocker_aware(manager, monkeypatch):
    write_policy(manager, prefer={"writing": "old:7b"})
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("old:7b", 3 * GB, "bbb"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    monkeypatch.setattr(manager, "running_models", lambda: set())
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "old:7b": {"last_used": "2020-01-01T00:00:00Z"},
    }}), encoding="utf-8")

    dry = manager.prune(apply=False)
    row = dry["removed"][0]
    assert row["removed"] is False and row["blockers"]
    assert "policy-preferred" in row["refused"]
    assert not manager.RECEIPTS.exists()  # gated dry-run writes no receipt

    _evaluated(manager, "old:7b")
    confirmed = manager.prune(apply=False, confirm="old:7b")
    assert confirmed["removed"][0]["blockers"]  # policy block still wins
    assert confirmed["removed"][0]["last_evaluated"] == "2026-11-30T00:00:00Z"


def test_prune_refuses_a_running_model(manager, monkeypatch):
    write_policy(manager)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("old:7b", 3 * GB, "bbb"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    monkeypatch.setattr(manager, "running_models", lambda: {"old:7b"})
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "old:7b": {"last_used": "2020-01-01T00:00:00Z"},
    }}), encoding="utf-8")
    _evaluated(manager, "old:7b")

    result = manager.prune(apply=True)
    assert result["removed"][0]["removed"] is False
    assert "currently loaded" in result["removed"][0]["refused"]


def test_coder_named_unused_model_has_no_special_deletion_path(manager, monkeypatch):
    write_policy(manager)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("qwen2.5-coder:7b", 3 * GB, "bbb"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    monkeypatch.setattr(manager, "running_models", lambda: set())
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "qwen2.5-coder:7b": {"last_used": "2020-01-01T00:00:00Z"},
    }}), encoding="utf-8")
    _evaluated(manager, "qwen2.5-coder:7b")

    dry = manager.prune(apply=False)
    assert dry["removed"][0]["name"] == "qwen2.5-coder:7b"
    assert dry["removed"][0]["blockers"] == []
    assert dry["removed"][0]["removed"] is False  # dry run only; no name-based shortcut


def test_prune_apply_removes_and_writes_a_receipt(manager, monkeypatch):
    write_policy(manager)
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("old:7b", 3 * GB, "bbb"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "old:7b": {"last_used": "2020-01-01T00:00:00Z"},
    }}), encoding="utf-8")

    calls = []

    class Done:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(manager, "running_models", lambda: set())
    _evaluated(manager, "old:7b")
    monkeypatch.setattr(manager.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd) or Done())

    result = manager.prune(apply=True)

    assert ["ollama", "rm", "old:7b"] in calls
    assert result["reclaimed_gb"] == 3.0
    receipt = json.loads(Path(result["receipt"]).read_text(encoding="utf-8"))
    assert receipt["removed"][0]["name"] == "old:7b"
    assert receipt["schema"] == "udos.ollama.prune/1"


def test_pull_refuses_below_the_disk_floor(manager, monkeypatch):
    write_policy(manager, min_free_disk_gb=30)
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 4.0)

    result = manager.pull("mistral:7b", apply=True)

    assert result["pulled"] is False
    assert "below the 30 GB floor" in result["refused"]



def test_pick_prefers_the_measured_ranking(manager):
    write_policy(manager, keep=["mistral:7b"])
    manager.RANKING_FILE.write_text(json.dumps({"order": ["codegemma:2b", "mistral:7b"]}),
                                    encoding="utf-8")

    result = manager.pick("writing")

    assert result["model"] == "codegemma:2b"
    assert result["source"] == "roundtable"


def test_pick_lets_policy_override_the_ranking(manager):
    """Latency is not faithfulness: the fast model is not always the right one."""
    write_policy(manager, keep=["mistral:7b", "llama3.2:3b"],
                 prefer={"writing": "mistral:7b", "drafting": "llama3.2:3b"})
    manager.RANKING_FILE.write_text(json.dumps({"order": ["llama3.2:3b", "mistral:7b"]}),
                                    encoding="utf-8")

    assert manager.pick("writing")["model"] == "mistral:7b"
    assert manager.pick("writing")["source"] == "policy.prefer"
    # A task policy is silent about falls through to the measurement.
    assert manager.pick("summarise")["model"] == "llama3.2:3b"
    assert manager.pick("summarise")["source"] == "roundtable"


def test_pick_ignores_a_prefer_entry_for_a_model_it_does_not_keep(manager):
    write_policy(manager, keep=["mistral:7b"], prefer={"writing": "gone:7b"})
    manager.RANKING_FILE.write_text(json.dumps({"order": ["mistral:7b"]}), encoding="utf-8")

    assert manager.pick("writing")["model"] == "mistral:7b"
    assert manager.pick("writing")["source"] == "roundtable"


def test_remove_refuses_a_pinned_model(manager, monkeypatch):
    write_policy(manager, keep=["mistral:7b"])
    monkeypatch.setattr(manager, "api_models", lambda: installed(("mistral:7b", 4 * GB, "aaa")))

    result = manager.remove("mistral:7b", apply=True)

    assert result["removed"] is False
    assert "pinned" in result["refused"]


def test_remove_deletes_and_writes_a_receipt(manager, monkeypatch):
    write_policy(manager, keep=["mistral:7b"])
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("broken:4b", 2 * GB, "bbb"),
    ))
    calls = []

    class Done:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(manager.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd) or Done())

    result = manager.remove("broken:4b", apply=True)

    assert ["ollama", "rm", "broken:4b"] in calls
    assert result["removed"] is True
    assert result["size_gb"] == 2.0
    assert Path(result["receipt"]).is_file()


def test_remove_refuses_a_model_that_is_not_installed(manager, monkeypatch):
    write_policy(manager)
    monkeypatch.setattr(manager, "api_models", lambda: installed(("mistral:7b", 4 * GB, "aaa")))

    assert manager.remove("absent:1b")["removed"] is False
    dry = manager.remove("broken:4b")
    assert dry["removed"] is False and "not installed" in dry["refused"]


def test_pick_falls_back_to_policy_without_a_ranking(manager):
    write_policy(manager, keep=["mistral:7b"])

    result = manager.pick("writing")

    assert result["model"] == "mistral:7b"
    assert result["source"] == "policy"


def test_lock_refuses_a_second_run_and_ignores_a_stale_one(manager):
    import os

    manager.acquire_lock()
    with pytest.raises(manager.Busy):
        manager.acquire_lock()
    manager.release_lock()

    # A crashed run must not block the library forever.
    manager.LOCK_FILE.write_text("999\n", encoding="utf-8")
    old = manager.time.time() - manager.LOCK_MAX_AGE - 5
    os.utime(manager.LOCK_FILE, (old, old))
    manager.acquire_lock()
    manager.release_lock()
    assert not manager.LOCK_FILE.exists()


def test_sync_catalogue_makes_the_lane_match_disk(manager, monkeypatch, tmp_path):
    write_policy(manager, writing_model="mistral:7b",
                 rejected={"qwen3:4b": "returned no text"})
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"), ("qwen3:4b", 2 * GB, "bbb"),
    ))
    catalogue = tmp_path / "catalogue.json"
    catalogue.write_text(json.dumps({"managed_lanes": [
        {"id": "ollama-models", "models": {"qwen3:4b": "stale"}},
        {"id": "other", "models": {}},
    ]}), encoding="utf-8")

    result = manager.sync_catalogue(catalogue, apply=True)

    lane = json.loads(catalogue.read_text(encoding="utf-8"))["managed_lanes"][0]
    assert lane["models"] == {"mistral:7b": "aaa", "qwen3:4b": "bbb"}
    assert lane["defaults"] == {"writing": "mistral:7b"}
    assert "qwen3:4b" in lane["rejected"]
    assert result["added"] == ["mistral:7b"]
    assert result["changed"] == ["qwen3:4b"]



def test_autopilot_prunes_first_then_ranks_only_what_is_installed(manager, monkeypatch):
    """Ranking a model that is not on disk would pull it as a side effect of measuring."""
    write_policy(manager, candidates=["mistral:7b", "absent:7b", "codegemma:2b"],
                 keep=["mistral:7b", "format-smith:latest"])
    monkeypatch.setattr(manager, "api_models", lambda: installed(
        ("mistral:7b", 4 * GB, "aaa"),
        ("codegemma:2b", 2 * GB, "bbb"),
        ("format-smith:latest", 1 * GB, "ccc"),
    ))
    monkeypatch.setattr(manager, "free_disk_gb", lambda: 500.0)
    manager.USAGE_FILE.write_text(json.dumps({"models": {
        "mistral:7b": {"last_used": "2026-11-30T00:00:00Z"},
        "codegemma:2b": {"last_used": "2026-11-30T00:00:00Z"},
        "format-smith:latest": {"last_used": "2026-11-30T00:00:00Z"},
    }}), encoding="utf-8")

    ranked: list[str] = []

    async def fake_roundtable(models, task="writing"):
        ranked.extend(models)
        return {"schema": "udos.ollama.ranking/1", "task": task, "order": list(models)}

    monkeypatch.setattr(manager, "roundtable", fake_roundtable)

    report = manager.autopilot(apply=False, rank_limit=3)

    assert ranked == ["mistral:7b", "codegemma:2b", "format-smith:latest"]
    # Candidates lead and the pinned remainder fills the limit; absent:7b is never measured.
    assert "absent:7b" not in ranked
    assert report["ranked"] == ranked
    assert report["applied"] is False
    assert "receipt" not in report  # a dry run leaves no receipt
