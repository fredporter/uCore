"""K01/C13 interest-digest preferences: validation, planner, persistence.

Covers subtask 0/1 of the K01 round: pure validation (unknown keys
refused by name, ceiling budgets, public layer refused, disabled digest
cannot carry enabled sources), the pure planner (pause/opt-in gate,
relevance threshold, item/network/storage caps, skipped reasons), and
profile-scoped round-trips through IdentityStoryStore variables.
"""
from __future__ import annotations

import pytest

from app.services import interest_profile as ip


def _factory_for(tmp_path, owner):
    # Production IdentityStoryStore(profile_id=...) suffixes the file per
    # profile; mirror that so alice/bob isolation is real, not faked.
    import hashlib

    from app.identity.story_store import IdentityStoryStore
    suffix = hashlib.sha256(owner.encode()).hexdigest()[:16]
    return lambda: IdentityStoryStore(data_file=tmp_path / f"identity-story-{suffix}.json")

def _prefs(**over):
    base = {
        "enabled": True,
        "cadence": "weekly",
        "relevance_threshold": 50,
        "keywords": ["#garden"],
        "sources": [{"url": "https://example.com/garden", "label": "Garden notes", "enabled": True, "keywords": ["#garden"]}],
        "budgets": {"max_items_per_run": 5, "max_time_seconds_per_run": 120, "max_storage_bytes": 1048576, "max_network_bytes_per_run": 1048576},
    }
    base.update(over)
    return base

def test_defaults_fail_closed(tmp_path):
    prefs = ip.load_preferences("alice", store_factory=_factory_for(tmp_path, "alice"))
    assert prefs["enabled"] is False
    assert prefs["paused"] is False
    assert prefs["sources"] == []
    assert ip.plan_digest(prefs)["state"] == "disabled"

def test_validate_roundtrip_and_persist_is_profile_scoped(tmp_path):
    alice = _factory_for(tmp_path, "alice")
    saved = ip.save_preferences("alice", _prefs(), store_factory=alice)
    assert saved["schema"] == ip.SCHEMA
    assert saved["budgets"]["max_items_per_run"] == 5
    assert ip.load_preferences("alice", store_factory=alice) == saved
    assert ip.load_preferences("bob", store_factory=_factory_for(tmp_path, "bob"))["enabled"] is False

def test_unknown_keys_refused_by_name():
    with pytest.raises(ip.PreferenceError, match=r"unknown key.*surprise"):
        ip.validate_preferences(_prefs(surprise=1))
    with pytest.raises(ip.PreferenceError, match=r"budgets: unknown key"):
        ip.validate_preferences(_prefs(budgets={"surprise": 1}))
    with pytest.raises(ip.PreferenceError, match=r"sources\[0\]: unknown key"):
        ip.validate_preferences(_prefs(sources=[{"url": "https://example.com", "enabled": True, "surprise": 1}]))

def test_budgets_ceiling_bounded():
    with pytest.raises(ip.PreferenceError, match="must not exceed 10"):
        ip.validate_preferences(_prefs(budgets={"max_items_per_run": 11}))
    with pytest.raises(ip.PreferenceError, match="must not exceed 5242880"):
        ip.validate_preferences(_prefs(budgets={"max_network_bytes_per_run": 5242881}))
    with pytest.raises(ip.PreferenceError, match="must be an integer"):
        ip.validate_preferences(_prefs(budgets={"max_items_per_run": True}))

def test_public_layer_refused():
    with pytest.raises(ip.PreferenceError, match="Layer 0 canon"):
        ip.validate_preferences(_prefs(vault_layer="public"))

def test_disabled_digest_cannot_carry_enabled_source():
    with pytest.raises(ip.PreferenceError, match="digest is enabled"):
        ip.validate_preferences(_prefs(enabled=False))
    # paused may store enabled sources; the planner gate enforces pause
    ok = ip.validate_preferences(_prefs(paused=True))
    assert ok["paused"] is True
    assert ip.plan_digest(ok)["state"] == "paused"

def test_bad_inputs_refused():
    with pytest.raises(ip.PreferenceError, match="cadence"):
        ip.validate_preferences(_prefs(cadence="hourly"))
    with pytest.raises(ip.PreferenceError, match=r"keywords\[0\]"):
        ip.validate_preferences(_prefs(keywords=["garden"]))
    with pytest.raises(ip.PreferenceError, match="http"):
        ip.validate_preferences(_prefs(sources=[{"url": "file:///etc/passwd", "enabled": True}]))
    with pytest.raises(ip.PreferenceError, match="duplicate"):
        ip.validate_preferences(_prefs(sources=[{"url": "https://example.com/a", "enabled": True}, {"url": "https://example.com/a", "enabled": False}]))
    with pytest.raises(ip.PreferenceError, match="at most 25"):
        ip.validate_preferences(_prefs(sources=[{"url": f"https://example.com/{i}", "enabled": True} for i in range(26)]))

def test_relevance_scoring_is_deterministic():
    prefs = ip.validate_preferences(_prefs())
    assert ip.relevance_score(prefs["sources"][0], prefs) == 80
    assert ip.relevance_score({"keywords": ["#other"]}, prefs) == 60
    assert ip.relevance_score({"keywords": []}, prefs) == 60
    assert ip.relevance_score({"keywords": []}, {"keywords": []}) == 50

def test_planner_caps_and_skips_with_reasons():
    sources = [{"url": f"https://example.com/{i}", "label": str(i), "enabled": True, "keywords": ["#garden"]} for i in range(4)]
    sources.append({"url": "https://example.com/off", "label": "off", "enabled": False, "keywords": []})
    prefs = ip.validate_preferences(_prefs(sources=sources, budgets={"max_items_per_run": 2, "max_time_seconds_per_run": 60, "max_storage_bytes": 1048576, "max_network_bytes_per_run": 1048576}))
    plan = ip.plan_digest(prefs)
    assert plan["state"] == "ready"
    assert len(plan["items"]) == 2
    reasons = {s["reason"] for s in plan["skipped"]}
    assert "per-run item budget reached" in reasons
    assert "source disabled" in reasons

def test_planner_threshold_and_network_budget():
    prefs = ip.validate_preferences(_prefs(relevance_threshold=90))
    plan = ip.plan_digest(prefs)
    assert plan["state"] == "empty"
    assert "below threshold" in plan["skipped"][0]["reason"]
    prefs = ip.validate_preferences(_prefs(budgets={"max_items_per_run": 5, "max_time_seconds_per_run": 60, "max_storage_bytes": 1048576, "max_network_bytes_per_run": 1000}))
    plan = ip.plan_digest(prefs)
    assert plan["state"] == "empty"
    assert "network budget" in plan["skipped"][0]["reason"]

def test_pause_resume_preserves_sources(tmp_path):
    factory = _factory_for(tmp_path, "alice")
    ip.save_preferences("alice", _prefs(), store_factory=factory)
    paused = ip.set_paused("alice", True, store_factory=factory)
    assert paused["paused"] is True
    assert paused["sources"][0]["enabled"] is True
    assert ip.plan_digest(paused)["state"] == "paused"
    resumed = ip.set_paused("alice", False, store_factory=factory)
    assert resumed["paused"] is False
    assert ip.plan_digest(resumed)["state"] == "ready"
