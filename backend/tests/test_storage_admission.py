"""Storage admission: snapshot, headroom, reservations and fallback.

Fixture-only: every path lives under tmp_path and the volume probe is fake.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from app.services.storage_admission import (
    AdmissionBlocked,
    StorageAdmission,
    fallback_plan,
    measure_tree_bytes,
)

MB = 1024 * 1024


@pytest.fixture
def volumes(tmp_path: Path):
    target = tmp_path / "Vault"
    staging = tmp_path / "runtime"
    target.mkdir()
    staging.mkdir()
    return target, staging


def _admission(tmp_path: Path, free=1000 * MB, total=2000 * MB, clock=None) -> StorageAdmission:
    return StorageAdmission(
        clock=clock,
        probe=lambda _path: (total, free),
        reservations_path=tmp_path / "runtime" / "storage" / "reservations.json",
    )


def _configure(monkeypatch, **values):
    from app.core.settings import settings

    defaults = {
        "storage_reserve_bytes": 100 * MB,
        "storage_max_staging_bytes": 500 * MB,
        "storage_max_concurrent_writes": 4,
        "storage_metric_ttl_seconds": 30.0,
        "storage_reservation_ttl_seconds": 900.0,
        "vault_quota_bytes": 0,
    }
    defaults.update(values)
    for name, value in defaults.items():
        monkeypatch.setattr(settings, name, value)


def test_snapshot_ready_with_headroom(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch)
    snapshot = _admission(tmp_path).snapshot(target=target, staging=staging)
    assert snapshot.status == "ready"
    assert snapshot.binding_constraint is None
    assert snapshot.volumes["target"].state == "ok"
    assert snapshot.reserve_bytes == 100 * MB
    assert snapshot.to_dict()["schema"] == "ucore.storage.snapshot/1"


def test_low_disk_blocks_and_names_the_constraint(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch)
    admission = _admission(tmp_path, free=150 * MB)
    decision = admission.admit(
        target=target, staging=staging, projected_peak_bytes=100 * MB, reserve=False
    )
    assert decision.allowed is False
    assert decision.binding_constraint.startswith("free_space:")
    assert decision.reasons[0]["severity"] == "block"
    # Read-only catalogue and search stay usable.
    assert decision.read_only_allowed is True
    assert any(item["action"] == "block_destructive" for item in decision.fallback)


def test_reservation_shrinks_available_and_blocks_the_next_writer(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_reserve_bytes=0)
    admission = _admission(tmp_path, free=300 * MB)
    first = admission.admit(target=target, staging=staging, projected_peak_bytes=200 * MB)
    assert first.allowed is True
    assert len(first.reservations) == 1
    second = admission.admit(target=target, staging=staging, projected_peak_bytes=200 * MB)
    assert second.allowed is False
    assert second.binding_constraint.startswith("reservations:")
    admission.release(first.reservations[0].id)
    third = admission.admit(target=target, staging=staging, projected_peak_bytes=200 * MB)
    assert third.allowed is True
    admission.release(third.reservations[0].id)


def test_concurrent_reservations_never_oversubscribe(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_reserve_bytes=0, storage_max_concurrent_writes=50)
    admission = _admission(tmp_path, free=10 * MB)
    decisions = []
    lock = threading.Lock()
    barrier = threading.Barrier(10)

    def worker():
        barrier.wait()
        decision = admission.admit(
            target=target, staging=staging, projected_peak_bytes=2 * MB
        )
        with lock:
            decisions.append(decision)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    granted = [item for item in decisions if item.allowed]
    assert len(granted) == 5
    assert len(decisions) == 10
    total = sum(item.reservations[0].bytes for item in granted)
    assert total <= 10 * MB
    registry = json.loads(
        (tmp_path / "runtime" / "storage" / "reservations.json").read_text(encoding="utf-8")
    )
    assert len(registry["reservations"]) == 5


def test_stale_metrics_block_writes_but_keep_reads(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_metric_ttl_seconds=30)
    now = [1000.0]
    state = {"fail": False}

    def probe(_path):
        if state["fail"]:
            raise OSError("volume did not answer")
        return (2000 * MB, 1000 * MB)

    admission = StorageAdmission(
        clock=lambda: now[0],
        probe=probe,
        reservations_path=tmp_path / "runtime" / "storage" / "reservations.json",
    )
    assert admission.snapshot(target=target).status == "ready"

    # The volume stops answering; the last good reading ages out and blocks writes.
    state["fail"] = True
    now[0] += 31
    decision = admission.admit(target=target, projected_peak_bytes=1 * MB, reserve=False)
    assert decision.allowed is False
    assert decision.binding_constraint == "stale_metrics:target"
    assert decision.read_only_allowed is True
    assert admission.snapshot(target=target).volumes["target"].error == ""



def test_unmounted_volume_blocks(monkeypatch, tmp_path, volumes):
    target, _staging = volumes
    _configure(monkeypatch)
    decision = _admission(tmp_path).admit(
        target=target,
        staging=tmp_path / "not-mounted",
        projected_peak_bytes=1 * MB,
        reserve=False,
    )
    assert decision.allowed is False
    assert decision.binding_constraint == "unmounted:staging"
def test_oversized_staging_is_rejected(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_max_staging_bytes=10 * MB)
    decision = _admission(tmp_path).admit(
        target=target,
        staging=staging,
        projected_peak_bytes=5 * MB,
        staging_bytes=11 * MB,
        reserve=False,
    )
    assert decision.allowed is False
    assert decision.binding_constraint == "staging_limit"


def test_quota_counts_projected_occupancy(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, vault_quota_bytes=50 * MB)
    decision = _admission(tmp_path).admit(
        target=target,
        staging=staging,
        projected_peak_bytes=20 * MB,
        vault_used_bytes=40 * MB,
        reserve=False,
    )
    assert decision.allowed is False
    assert decision.binding_constraint == "quota"


def test_low_margin_is_constrained_not_blocked(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_reserve_bytes=10 * MB)
    decision = _admission(tmp_path, free=150 * MB).admit(
        target=target,
        staging=staging,
        projected_peak_bytes=120 * MB,
        reserve=False,
    )
    assert decision.allowed is True
    assert decision.snapshot.status == "constrained"
    assert decision.binding_constraint.startswith("low_margin:")


def test_expired_and_dead_owner_reservations_are_reaped(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_reserve_bytes=0)
    now = [1000.0]
    admission = _admission(tmp_path, free=100 * MB, clock=lambda: now[0])
    first = admission.admit(target=target, staging=staging, projected_peak_bytes=90 * MB)
    assert first.allowed is True

    # Another writer later sees the reservation until it expires.
    now[0] += 899
    assert admission.active_reservations()
    now[0] += 2
    assert admission.active_reservations() == []
    assert admission.reap() == 1
    assert admission.admit(target=target, staging=staging, projected_peak_bytes=90 * MB).allowed


def test_trash_and_snapshots_count_as_occupied(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, vault_quota_bytes=100 * MB)
    trash = target / "Trash" / "Binders" / "old"
    trash.mkdir(parents=True)
    (trash / "draft.md").write_bytes(b"x" * 30)
    assert measure_tree_bytes(target / "Trash") == 30
    decision = _admission(tmp_path).admit(
        target=target,
        staging=staging,
        projected_peak_bytes=10 * MB,
        vault_used_bytes=90 * MB,
        trash_path=target / "Trash",
        reserve=False,
    )
    assert decision.allowed is False
    assert decision.binding_constraint == "quota"
    assert decision.snapshot.trash_bytes == 30


def test_hold_releases_its_reservation(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch, storage_reserve_bytes=0)
    admission = _admission(tmp_path, free=100 * MB)
    with admission.hold(target=target, staging=staging, projected_peak_bytes=50 * MB):
        assert len(admission.active_reservations()) == 1
    assert admission.active_reservations() == []


def test_hold_raises_with_a_decision(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch)
    admission = _admission(tmp_path, free=10 * MB)
    with pytest.raises(AdmissionBlocked) as caught:
        with admission.hold(target=target, projected_peak_bytes=50 * MB):
            pytest.fail("blocked admission must not enter the body")
    assert caught.value.decision.binding_constraint.startswith("free_space:")


def test_fallback_plan_never_prunes_preserved_items():
    from app.services.storage_admission import StorageSnapshot

    blocked = StorageSnapshot(status="blocked", binding_constraint="free_space:device:1")
    plan = fallback_plan(blocked)
    assert [item["action"] for item in plan] == [
        "evict",
        "reduce_batch",
        "defer",
        "block_destructive",
        "refuse_prune",
    ]
    assert plan[-1]["target"] == "pinned,unverified-originals,recovery-copies"
    assert fallback_plan(StorageSnapshot(status="ready", binding_constraint=None)) == []


def test_unsupported_metrics_are_reported_not_guessed(monkeypatch, tmp_path, volumes):
    target, staging = volumes
    _configure(monkeypatch)
    snapshot = _admission(tmp_path).snapshot(
        target=target,
        staging=staging,
        unsupported=["provider_quota:google", "device_limits:android"],
        recovery={"fixity_status": "verified", "last_verified_at": "2026-11-29T20:00:00Z"},
    )
    payload = snapshot.to_dict()
    assert payload["unsupported"] == ["provider_quota:google", "device_limits:android"]
    assert payload["recovery"]["fixity_status"] == "verified"

