"""Clipboard watcher tests with a simulated macOS pasteboard."""
import sys
from types import SimpleNamespace

from app.clipboard import clipboard_watcher


def test_capture_only_new_plain_text_and_skip_generated_or_private_items(monkeypatch):
    pasteboard = SimpleNamespace(revision=1, formats=[], text="already copied")
    pasteboard.changeCount = lambda: pasteboard.revision
    pasteboard.types = lambda: pasteboard.formats
    pasteboard.stringForType_ = lambda _: pasteboard.text
    monkeypatch.setitem(sys.modules, "AppKit", SimpleNamespace(
        NSPasteboard=SimpleNamespace(generalPasteboard=lambda: pasteboard),
        NSPasteboardTypeString="public.utf8-plain-text",
    ))
    items = []
    monkeypatch.setattr(clipboard_watcher, "add_clipboard_item", lambda **item: items.append(item))
    monkeypatch.setattr(clipboard_watcher, "cleanup_history", lambda **_: None)

    watcher = clipboard_watcher.ClipboardWatcher()
    assert not watcher.poll()

    for marker in clipboard_watcher.EXCLUDED_TYPES:
        pasteboard.revision += 1
        pasteboard.formats = [marker]
        pasteboard.text = "excluded"
        assert not watcher.poll()

    pasteboard.revision += 1
    pasteboard.formats = []
    pasteboard.text = "X" * (clipboard_watcher.MAX_CAPTURE_BYTES + 1)
    assert not watcher.poll()

    pasteboard.revision += 1
    pasteboard.text = "copy\n"
    assert watcher.poll()
    assert not watcher.poll()
    assert items == [{
        "source": "user_copy", "type": "text", "content": "copy\n",
        "deduplicate_latest": True,
    }]
