"""Shadow window check: accruing, and — when asked — actually clean.

The 4 December window accrued every night and still recorded 749 owner-lagging job
verdicts. The check printed "window accruing" and exited 0, so ``--require-clean`` is
what makes the Cronova cutover precondition executable instead of a judgement call
about a green light.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location(
    "shadow_window_check", SCRIPTS / "shadow_window_check.py"
)
shadow_window_check = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(shadow_window_check)

INSTALLATION = "host-x"


def write_day(root: Path, day: str, *, at: str, lagging: int = 0,
              installation: str = INSTALLATION) -> None:
    disagreements = [
        {"skill_id": f"job-{index}", "verdict": "owner-lagging", "at": at}
        for index in range(lagging)
    ]
    (root / f"{day}.jsonl").write_text(
        json.dumps(
            {
                "at": at,
                "agrees": 9 - lagging if lagging < 9 else 0,
                "disagreements": disagreements,
                "installation": installation,
            }
        )
        + "\n",
        encoding="utf-8",
    )


def accruing_window(root: Path, *, lagging: int = 0, installation: str = INSTALLATION) -> None:
    """Seven nights ending today, written a minute ago, so nothing is stale."""
    moment = datetime.now(UTC) - timedelta(minutes=1)
    for offset in range(7):
        day = (moment - timedelta(days=6 - offset)).date().isoformat()
        write_day(
            root,
            day,
            at=(moment - timedelta(days=6 - offset)).isoformat(),
            lagging=lagging if offset == 0 else 0,
            installation=installation,
        )


def test_a_dirty_window_still_accrues_but_fails_require_clean(tmp_path, monkeypatch):
    from app.services import maintenance_shadow

    root = tmp_path / "shadow"
    root.mkdir()
    monkeypatch.setattr(maintenance_shadow, "receipts_dir", lambda: root)
    accruing_window(root, lagging=60)

    lenient = shadow_window_check.check(installation=INSTALLATION)
    strict = shadow_window_check.check(require_clean=True, installation=INSTALLATION)

    assert lenient["ok"] is True
    assert lenient["clean"] is False
    assert strict["ok"] is False
    assert strict["problems"]
    # The true total, not the 50-item payload cap: "50 disagreement(s)" understated it.
    assert strict["disagreements_total"] == 60
    assert any("60 owner disagreement(s)" in problem for problem in strict["problems"])


def test_a_clean_complete_window_passes_both(tmp_path, monkeypatch):
    from app.services import maintenance_shadow

    root = tmp_path / "shadow"
    root.mkdir()
    monkeypatch.setattr(maintenance_shadow, "receipts_dir", lambda: root)
    accruing_window(root)

    report = shadow_window_check.check(require_clean=True, installation=INSTALLATION)

    assert report["days"] == 7
    assert report["clean"] is True
    assert report["disagreements_total"] == 0
    assert report["problems"] == []
    assert report["ok"] is True


def test_identity_drift_only_blocks_the_strict_check(tmp_path, monkeypatch):
    from app.services import maintenance_shadow

    root = tmp_path / "shadow"
    root.mkdir()
    monkeypatch.setattr(maintenance_shadow, "receipts_dir", lambda: root)
    accruing_window(root, installation="other-host")

    lenient = shadow_window_check.check(installation=INSTALLATION)
    strict = shadow_window_check.check(require_clean=True, installation=INSTALLATION)

    assert lenient["ok"] is True
    assert strict["ok"] is False
    assert any("other identity" in problem for problem in strict["problems"])


def test_a_stalled_window_fails_with_or_without_require_clean(tmp_path, monkeypatch):
    from app.services import maintenance_shadow

    root = tmp_path / "shadow"
    root.mkdir()
    monkeypatch.setattr(maintenance_shadow, "receipts_dir", lambda: root)

    for report_required in (False, True):
        report = shadow_window_check.check(
            require_clean=report_required, installation=INSTALLATION
        )
        assert report["ok"] is False
        assert report["stalled"] is True
        assert any("no shadow receipts" in problem for problem in report["problems"])


def test_the_cli_exits_non_zero_when_the_window_is_not_clean(tmp_path, monkeypatch, capsys):
    from app.services import maintenance_shadow

    root = tmp_path / "shadow"
    root.mkdir()
    monkeypatch.setattr(maintenance_shadow, "receipts_dir", lambda: root)
    accruing_window(root, lagging=60)
    monkeypatch.setattr(shadow_window_check, "_identity", lambda: INSTALLATION)
    monkeypatch.setattr(sys, "argv", ["shadow_window_check.py", "--require-clean"])

    assert shadow_window_check.main() == 1
    printed = capsys.readouterr().out
    assert "NOT CLEAN" in printed
    assert "60 owner disagreement(s)" in printed

    monkeypatch.setattr(sys, "argv", ["shadow_window_check.py"])
    assert shadow_window_check.main() == 0
