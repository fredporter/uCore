from __future__ import annotations

from app.extensions.adapters import ucode_runtime_adapter as adapter


def test_runtime_resolution_prioritises_active_ucode_checkout(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(adapter, "_ensure_ucode_path", lambda: calls.append("path"))

    class Provider:
        handler = object()

    def import_module(name: str):
        calls.append(f"import:{name}")
        return Provider

    monkeypatch.setattr(adapter.importlib, "import_module", import_module)

    assert adapter._resolve_callable("ucode_runtime.terminal_runtime.handler") is Provider.handler
    assert calls == ["path", "import:ucode_runtime.terminal_runtime"]
