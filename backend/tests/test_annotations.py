"""Annotations: storage, receipts and delivery to the card session."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import annotations as ann

PNG = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(ann.settings, "udos_home", tmp_path)
    return tmp_path


def test_annotation_is_stored_and_delivered(home, monkeypatch) -> None:
    delivered = {}

    def fake_send(card, text):
        delivered["card"] = card
        delivered["text"] = text
        return {"attempted": True, "ok": True, "session_state": "running", "reason": ""}

    monkeypatch.setattr(ann, "_send_session", fake_send)
    result = ann.save_annotation(
        "69a7d",
        "The bullets should mention the edition number.",
        [{"x": 10, "y": 20, "w": 100, "h": 40}],
        PNG,
        surface="http://127.0.0.1:5300/",
    )

    assert result["shapes"] == 1
    assert result["delivery"]["ok"] is True
    receipt = json.loads(Path(result["receipt"]).read_text())
    assert receipt["schema"] == "ucore.approval.annotation/1"
    assert receipt["image_sha256"] == result["image_sha256"]
    assert Path(receipt["image"]).is_file()
    assert "The bullets should mention" in delivered["text"]
    assert "http://127.0.0.1:5300/" in delivered["text"]


def test_delivery_failure_is_recorded_not_raised(home, monkeypatch) -> None:
    monkeypatch.setattr(
        ann,
        "_send_session",
        lambda card, text: {"attempted": True, "ok": False, "reason": "no live card session; queued"},
    )
    result = ann.save_annotation("69a7d", "Queue this.", [], PNG)
    assert result["delivery"]["ok"] is False
    assert "queued" in result["delivery"]["reason"]


def test_note_is_required(home) -> None:
    with pytest.raises(ann.AnnotationError):
        ann.save_annotation("69a7d", "   ", [], PNG)


def test_image_must_be_png(home) -> None:
    with pytest.raises(ann.AnnotationError):
        ann.save_annotation("69a7d", "note", [], "data:image/jpeg;base64,AAAA")


def test_shape_cap(home) -> None:
    with pytest.raises(ann.AnnotationError):
        ann.save_annotation("69a7d", "note", [{}] * (ann.MAX_SHAPES + 1), PNG)


def test_no_live_session_queues_without_posting(home, monkeypatch) -> None:
    monkeypatch.setattr(ann, "_session_state", lambda card: None)

    def fail(*args, **kwargs):
        raise AssertionError("must not post when the card has no session")

    monkeypatch.setattr(ann.urllib.request, "urlopen", fail)
    result = ann._send_session("69a7d", "hello")
    assert result == {
        "attempted": False,
        "ok": False,
        "session_state": None,
        "reason": "no live card session",
    }


def test_running_session_is_delivered(home, monkeypatch) -> None:
    sent = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return json.dumps({"result": {"data": {"ok": True}}}).encode()

    def fake_urlopen(request, timeout=0):
        sent["url"] = request.full_url
        sent["body"] = json.loads(request.data)
        return Response()

    monkeypatch.setattr(ann, "_session_state", lambda card: "running")
    monkeypatch.setattr(ann.urllib.request, "urlopen", fake_urlopen)
    result = ann._send_session("bf1e6", "please look at the header")
    assert result["ok"] is True
    assert result["attempted"] is True
    assert sent["body"] == {"taskId": "bf1e6", "text": "please look at the header"}


def test_capture_writes_the_screenshot(home, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ann, "_node_binary", lambda: "/usr/bin/true")
    monkeypatch.setattr(ann, "_repo_root", lambda: tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "capture_preview.mjs").write_text("// stub")
    (tmp_path / "frontend-vue").mkdir()

    class Done:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(args, **kwargs):
        Path(args[3]).parent.mkdir(parents=True, exist_ok=True)
        Path(args[3]).write_bytes(b"\x89PNG\r\n")
        return Done()

    monkeypatch.setattr(ann.subprocess, "run", fake_run)
    result = ann.capture_preview("69a7d", "http://127.0.0.1:5300/")
    assert result["bytes"] == 6
    assert ann.capture_path("69a7d").is_file()

def test_text_only_note_uses_the_cards_board(home, monkeypatch) -> None:
    delivered = []

    def send(card, message, *, workspace):
        delivered.append((card, message, workspace))
        return {"ok": True}

    monkeypatch.setattr(ann, "_send_session", send)
    result = ann.save_annotation("3f238", "Review the pattern editor", [], "", workspace="groovebox")
    assert result["image"] is None
    assert delivered[0][0] == "3f238"
    assert "Review the pattern editor" in delivered[0][1]
    assert delivered[0][2] == "groovebox"
