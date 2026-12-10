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


def test_register_routes_delegates_ceefax_and_bbcsdl_with_shared_store(monkeypatch):
    app: dict[object, object] = {}
    store_key = object()
    store = object()
    calls: list[tuple[str, object, object] | tuple[str]] = []

    def store_factory():
        calls.append(("factory",))
        return store

    def register_ceefax(received_app, received_store):
        calls.append(("ceefax", received_app, received_store))

    def register_bbcsdl(received_app, received_store):
        calls.append(("bbcsdl", received_app, received_store))

    providers = {
        adapter.DEFAULT_CEEFAX_STORE_FACTORY: store_factory,
        adapter.DEFAULT_CEEFAX_REGISTRAR: register_ceefax,
        adapter.DEFAULT_BBCSDL_REGISTRAR: register_bbcsdl,
    }
    monkeypatch.setattr(adapter, "_resolve_callable", providers.get)

    adapter.register_routes(app, store_key)

    assert app[store_key] is store
    assert calls == [
        ("factory",),
        ("ceefax", app, store),
        ("bbcsdl", app, store),
    ]


def test_register_depot_routes_delegates_to_the_runtime_registrar(monkeypatch):
    registered: list[object] = []
    app = object()

    providers = {
        adapter.DEFAULT_DEPOT_REGISTRAR: lambda received_app: registered.append(received_app)
    }
    monkeypatch.setattr(adapter, "_resolve_callable", providers.get)

    adapter.register_depot_routes(app)

    assert registered == [app]


def test_register_depot_routes_fails_loudly_without_a_registrar(monkeypatch):
    monkeypatch.setattr(adapter, "_resolve_callable", lambda _path: None)

    try:
        adapter.register_depot_routes(object())
    except RuntimeError as exc:
        assert "Depot status registrar" in str(exc)
    else:  # pragma: no cover - the raise above is the contract
        raise AssertionError("register_depot_routes must raise without a registrar")


def test_terminal_websocket_protocol_contract(monkeypatch):
    """Verify the terminal runtime WebSocket protocol contract:
    ready, output, submit, prompt, error messages are well-formed."""
    import asyncio
    import os
    import sys
    from pathlib import Path

    # Ensure uCode path is available for imports (same convention as the
    # adapter and smoke_split_repo_imports: UCORE_UCODE_PATH wins, ~/Code/uCode
    # is only the local-dev fallback — CI sets the env var to its checkout).
    ucode_path = Path(
        os.environ.get("UCORE_UCODE_PATH", str(Path.home() / "Code" / "uCode"))
    ).expanduser()
    if str(ucode_path) not in sys.path:
        sys.path.insert(0, str(ucode_path))

    import ucode_runtime.interpreter_session as interpreter
    import ucode_runtime.terminal_runtime as runtime

    messages: list[dict] = []

    class Socket:
        closed = False
        async def prepare(self, request): pass
        async def send_json(self, value): messages.append(value)
        async def close(self, **kwargs): self.closed = True
        def __aiter__(self): return self
        async def __anext__(self): raise StopAsyncIteration

    class FakeInterpreterSession:
        def __init__(self, session_id: str = "session-aaaa-0001") -> None:
            self.session_id = session_id
            self.cols = 40
            self.rows = 25
            self.written: list[str] = []
            self.alive_state = True

        def attach(self):
            return asyncio.Queue(), False

        def detach(self, attachment) -> None:
            pass

        def alive(self) -> bool:
            return self.alive_state

        def write(self, data: str) -> None:
            self.written.append(data)

        def resize(self, cols: int, rows: int) -> None:
            self.cols, self.rows = cols, rows

        async def stop(self) -> None:
            self.alive_state = False

    class FakeRegistry:
        def __init__(self, session: FakeInterpreterSession) -> None:
            self.session = session

        async def acquire(self, session_id, command, *, cols=40, rows=25, startup_input=""):
            return self.session, False

        async def stop(self, session_id: str) -> None:
            await self.session.stop()

    class FakeRequest:
        def __init__(self, query: dict[str, str] | None = None) -> None:
            self.query = query or {}

    monkeypatch.setattr(runtime.web, 'WebSocketResponse', lambda **kwargs: Socket())
    monkeypatch.setattr(interpreter, 'interpreter_sessions', FakeRegistry(FakeInterpreterSession()))
    monkeypatch.setattr(runtime, 'resolve_terminal_basic_command', lambda: __import__('pathlib').Path('/packaged/bbcbasic'))

    asyncio.run(runtime.handle_terminal_runtime_ws(FakeRequest()))

    # Verify protocol contract: ready message first
    assert len(messages) >= 1
    ready = messages[0]
    assert ready["type"] == "ready"
    assert ready["runtime"] == "ucode-bbc-basic"
    assert "sessionId" in ready
    assert isinstance(ready["resumed"], bool)
    assert isinstance(ready["replayed"], bool)
    assert ready["cols"] == 40
    assert ready["rows"] == 25
    assert ready["prompt"] == "uCode>"

    # Verify no error messages for valid connection
    error_messages = [m for m in messages if m.get("type") == "error"]
    assert len(error_messages) == 0, f"Unexpected error messages: {error_messages}"

    # Verify output messages have correct structure
    output_messages = [m for m in messages if m.get("type") == "output"]
    for msg in output_messages:
        assert "data" in msg
        assert isinstance(msg["data"], str)

    # Verify prompt messages (if any) have correct structure
    prompt_messages = [m for m in messages if m.get("type") == "prompt"]
    for msg in prompt_messages:
        assert "state" in msg
        assert msg["state"] in ("idle", "busy")
