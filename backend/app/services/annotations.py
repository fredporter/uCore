"""Approval annotations — notes and markup delivered to a card's Cline session.

Owner: uCore Engineering tooling. Writes under
``$UDOS_HOME/runtime/approvals/<card>/`` only. An annotation is *input*: it can
never approve, merge or grant anything.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger("ucore.annotations")

SCHEMA = "ucore.approval.annotation/1"
MAX_NOTE = 4000
MAX_SHAPES = 60
_DELIVERY_LOCK = threading.Lock()
_ANNOTATION_ID = re.compile(r"\d{8}T\d{6}-[a-f0-9]{8}")
MAX_IMAGE_BYTES = 4 * 1024 * 1024
BOARD_INPUT_URL = "http://127.0.0.1:3484/api/trpc/runtime.sendTaskSessionInput"
BOARD_STATE_URL = (
    "http://127.0.0.1:3484/api/trpc/workspace.getState?input=%7B%22json%22%3Anull%7D"
)
BOARD_HEADERS = {"content-type": "application/json", "x-kanban-workspace-id": "ucore"}


class AnnotationError(RuntimeError):
    """An annotation could not be captured, stored or delivered."""


def card_root(card: str) -> Path:
    return settings.udos_home / "runtime" / "approvals" / card


def capture_path(card: str) -> Path:
    return card_root(card) / "capture.png"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _node_binary() -> str:
    found = shutil.which("node")
    if found:
        return found
    candidates = sorted(
        (Path.home() / ".nvm" / "versions" / "node").glob("*/bin/node"), reverse=True
    )
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    raise AnnotationError("node not found; install the engineering toolchain")


def capture_preview(card: str, url: str) -> dict[str, Any]:
    """Screenshot the card preview with WebKit so the surface can be marked up."""
    script = _repo_root() / "scripts" / "capture_preview.mjs"
    if not script.is_file():
        raise AnnotationError("scripts/capture_preview.mjs not found")
    frontend = _repo_root() / "frontend-vue"
    out = capture_path(card)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [_node_binary(), str(script), url, str(out)],
            cwd=str(frontend),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise AnnotationError(f"capture failed: {exc}") from exc
    if result.returncode != 0 or not out.is_file():
        detail = (result.stderr or result.stdout or "").strip()[-300:]
        raise AnnotationError(f"capture failed: {detail}")
    return {
        "card": card,
        "url": url,
        "bytes": out.stat().st_size,
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "captured_at": datetime.now(tz=UTC).isoformat(),
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.replace(handle.name, path)


def _decode_image(data_url: str) -> bytes:
    prefix = "data:image/png;base64,"
    if not data_url.startswith(prefix):
        raise AnnotationError("image must be a PNG data URL")
    try:
        raw = base64.b64decode(data_url[len(prefix):], validate=True)
    except (ValueError, IndexError) as exc:
        raise AnnotationError("image data is not valid base64") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise AnnotationError("annotation image is too large")
    return raw


def _session_state(card: str, *, workspace: str = "ucore") -> str | None:
    """The card's own session state, or None when the card has no session."""
    request = urllib.request.Request(BOARD_STATE_URL, headers={**BOARD_HEADERS, "x-kanban-workspace-id": workspace})
    with urllib.request.urlopen(request, timeout=10) as response:
        body = json.loads(response.read() or b"{}")
    sessions = ((body.get("result") or {}).get("data") or {}).get("sessions") or {}
    session = sessions.get(card) or {}
    return session.get("state")


def _send_session(card: str, text: str, *, workspace: str = "ucore") -> dict[str, Any]:
    """Deliver to the card session. A card with no live session is queued.

    ``runtime.sendTaskSessionInput`` answers ``ok`` even when the card has no
    session of its own (it reports another session's state), so presence of the
    card's session is checked first and the answer is never trusted alone.
    """
    try:
        state = _session_state(card) if workspace == "ucore" else _session_state(card, workspace=workspace)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"attempted": False, "ok": False, "reason": f"board runtime unavailable: {exc}"}
    if state != "running":
        return {
            "attempted": False,
            "ok": False,
            "session_state": state,
            "reason": "no live card session",
        }

    payload = json.dumps({"taskId": card, "text": text}).encode()
    request = urllib.request.Request(
        BOARD_INPUT_URL, data=payload, method="POST", headers={**BOARD_HEADERS, "x-kanban-workspace-id": workspace}
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = json.loads(response.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"attempted": True, "ok": False, "session_state": state, "reason": f"delivery failed: {exc}"}
    accepted = bool(((body.get("result") or {}).get("data") or {}).get("ok"))
    return {
        "attempted": True,
        "ok": accepted,
        "session_state": state,
        "reason": "" if accepted else "runtime refused the input; stored for retry",
    }


def _message(card: str, note: str, surface: str, shapes: int, image: Path | None) -> str:
    lines = [f"Annotation on card {card} from the Approvals surface."]
    if surface:
        lines.append(f"Surface: {surface}")
    if image is not None:
        lines.append(f"Markup: {shapes} region(s); image: {image}")
    lines.append("")
    lines.append(note)
    return "\n".join(lines)


def save_annotation(
    card: str,
    note: str,
    shapes: list[dict[str, Any]],
    image_data_url: str,
    surface: str = "",
    *,
    workspace: str = "ucore",
) -> dict[str, Any]:
    """Store the markup and deliver it to the card's session, with a receipt."""
    note = (note or "").strip()
    if not note:
        raise AnnotationError("a note is required")
    if len(note) > MAX_NOTE:
        raise AnnotationError(f"note exceeds {MAX_NOTE} characters")
    if not isinstance(shapes, list) or len(shapes) > MAX_SHAPES:
        raise AnnotationError(f"at most {MAX_SHAPES} markup shapes are allowed")

    if shapes and not image_data_url:
        raise AnnotationError("markup requires a preview capture")
    image = _decode_image(image_data_url) if image_data_url else b""
    annotation_id = (
        f"{datetime.now(tz=UTC).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    )
    directory = card_root(card) / "annotations"
    directory.mkdir(parents=True, exist_ok=True)
    image_path = directory / f"{annotation_id}.png" if image else None
    if image_path is not None:
        image_path.write_bytes(image)

    receipt: dict[str, Any] = {
        "schema": SCHEMA,
        "id": annotation_id,
        "card": card,
        "created_at": datetime.now(tz=UTC).isoformat(),
        "surface": surface,
        "note": note,
        "note_sha256": hashlib.sha256(note.encode()).hexdigest(),
        "image": str(image_path) if image_path is not None else None,
        "image_sha256": hashlib.sha256(image).hexdigest() if image else None,
        "image_bytes": len(image),
        "shapes": shapes,
    }
    delivery_options = {} if workspace == "ucore" else {"workspace": workspace}
    receipt["workspace"] = workspace
    receipt["delivery"] = _send_session(
        card, _message(card, note, surface, len(shapes), image_path), **delivery_options
    )
    receipt_path = directory / f"{annotation_id}.json"
    _write_json(receipt_path, receipt)

    return {
        "id": annotation_id,
        "card": card,
        "created_at": receipt["created_at"],
        "image": str(image_path) if image_path is not None else None,
        "image_sha256": receipt["image_sha256"],
        "shapes": len(shapes),
        "delivery": receipt["delivery"],
        "receipt": str(receipt_path),
    }


def _annotation_path(card: str, annotation: str) -> Path:
    if not _ANNOTATION_ID.fullmatch(annotation):
        raise AnnotationError("Invalid annotation reference")
    return card_root(card) / "annotations" / f"{annotation}.json"


def list_annotations(card: str, workspace: str) -> list[dict[str, Any]]:
    directory = card_root(card) / "annotations"
    results = []
    for path in sorted(directory.glob("*.json"), reverse=True)[:20]:
        try:
            receipt = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if receipt.get("card") == card and receipt.get("workspace", "ucore") == workspace:
            results.append({key: receipt[key] for key in ("id", "note", "delivery") if key in receipt})
    return results


def retry_annotation(card: str, annotation: str, workspace: str) -> dict[str, Any]:
    """Retry an undelivered receipt without creating a second note."""
    path = _annotation_path(card, annotation)
    with _DELIVERY_LOCK:
        try:
            receipt = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise AnnotationError("Saved annotation unavailable") from exc
        if receipt.get("card") != card or receipt.get("workspace", "ucore") != workspace:
            raise AnnotationError("Saved annotation unavailable")
        delivery = receipt.get("delivery") or {}
        if delivery.get("ok"):
            return {"id": annotation, "delivery": delivery}
        if delivery.get("attempted"):
            raise AnnotationError("A send was already attempted. Check the Cline session before sending again.")

        # Persist in-flight delivery before posting so an interrupted request
        # cannot replay a note whose previous delivery is uncertain.
        receipt["delivery"] = {"attempted": True, "ok": False, "reason": "Delivery result unknown"}
        _write_json(path, receipt)
        image = path.with_suffix(".png") if receipt.get("image") else None
        receipt["delivery"] = _send_session(
            card,
            _message(card, receipt["note"], receipt.get("surface", ""), len(receipt.get("shapes", [])), image),
            workspace=workspace,
        )
        _write_json(path, receipt)
        return {"id": annotation, "delivery": receipt["delivery"]}
