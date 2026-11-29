"""Integration tests for clipboard buffer snack APIs."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from app.api.snacks import register_snack_routes


class ClipboardAPITest(AioHTTPTestCase):
    async def get_application(self):
        app = web.Application()
        register_snack_routes(app)
        return app

    async def asyncSetUp(self):
        await super().asyncSetUp()
        import app.api.snacks as snacks_api
        import app.clipboard.clipboard_buffer as cb

        self._temp_dir = TemporaryDirectory(prefix="ucore-clipboard-tests-")
        self.tmp = Path(self._temp_dir.name)
        self._original_paths = (cb.BASE_DIR, cb.JSONL_PATH, cb.SQLITE_PATH, cb.IMAGES_DIR)

        cb.BASE_DIR = self.tmp
        cb.JSONL_PATH = self.tmp / "clipboard.jsonl"
        cb.SQLITE_PATH = self.tmp / "clipboard.db"
        cb.IMAGES_DIR = self.tmp / "images"

        self._clipboard_text = ""

        def fake_copy(text: str) -> None:
            self._clipboard_text = text

        def fake_read() -> str:
            return self._clipboard_text

        self._orig_copy = cb.copy_text_to_clipboard
        self._orig_read = cb.read_clipboard_text
        cb.copy_text_to_clipboard = fake_copy
        cb.read_clipboard_text = fake_read
        self._orig_api_copy = snacks_api.copy_text_to_clipboard
        snacks_api.copy_text_to_clipboard = fake_copy

    async def asyncTearDown(self):
        import app.api.snacks as snacks_api
        import app.clipboard.clipboard_buffer as cb

        cb.copy_text_to_clipboard = self._orig_copy
        cb.read_clipboard_text = self._orig_read
        snacks_api.copy_text_to_clipboard = self._orig_api_copy

        cb.BASE_DIR, cb.JSONL_PATH, cb.SQLITE_PATH, cb.IMAGES_DIR = self._original_paths
        self._temp_dir.cleanup()
        await super().asyncTearDown()

    async def test_save_and_list(self):
        resp = await self.client.post(
            "/api/snacks/clipboard/save",
            json={"content": "hello world", "source": "test", "pinned": True},
        )
        assert resp.status == 201
        saved = await resp.json()
        assert saved["pinned"] is True

        lr = await self.client.get("/api/snacks/clipboard?limit=10")
        assert lr.status == 200
        data = await lr.json()
        assert data["count"] == 1
        assert data["items"][0]["content"] == "hello world"

    async def test_save_empty_content(self):
        resp = await self.client.post("/api/snacks/clipboard/save", json={"content": ""})
        assert resp.status == 400
        data = await resp.json()
        assert "error" in data

    async def test_save_invalid_json(self):
        resp = await self.client.post("/api/snacks/clipboard/save", data=b"not json",
                                       headers={"Content-Type": "application/json"})
        assert resp.status == 400

    async def test_search_pin_delete(self):
        r1 = await self.client.post("/api/snacks/clipboard/save", json={"content": "alpha task", "pinned": False})
        item = await r1.json()
        item_id = item["id"]

        sr = await self.client.get("/api/snacks/clipboard/search?q=alpha")
        assert sr.status == 200
        sdata = await sr.json()
        assert sdata["count"] == 1

        pr = await self.client.post(f"/api/snacks/clipboard/{item_id}/pin", json={"pinned": True})
        assert pr.status == 200

        dr = await self.client.delete(f"/api/snacks/clipboard/{item_id}")
        assert dr.status == 200

    async def test_search_empty_query(self):
        resp = await self.client.get("/api/snacks/clipboard/search?q=")
        assert resp.status == 400

    async def test_pin_nonexistent(self):
        resp = await self.client.post("/api/snacks/clipboard/nonexistent/pin", json={"pinned": True})
        assert resp.status == 404

    async def test_delete_nonexistent(self):
        resp = await self.client.delete("/api/snacks/clipboard/nonexistent")
        assert resp.status == 404

    async def test_unpin(self):
        r1 = await self.client.post("/api/snacks/clipboard/save", json={"content": "unpin me", "pinned": True})
        item = await r1.json()
        item_id = item["id"]

        pr = await self.client.post(f"/api/snacks/clipboard/{item_id}/pin", json={"pinned": False})
        assert pr.status == 200

    async def test_capture_and_paste(self):
        self._clipboard_text = "copied from mac"
        cap = await self.client.post("/api/snacks/clipboard/capture", json={"source": "user_copy"})
        assert cap.status == 201
        item = await cap.json()

        self._clipboard_text = ""
        paste = await self.client.post(f"/api/snacks/clipboard/{item['id']}/paste")
        assert paste.status == 200
        assert self._clipboard_text == "copied from mac"

    async def test_paste_nonexistent(self):
        resp = await self.client.post("/api/snacks/clipboard/nonexistent/paste")
        assert resp.status == 404

    async def test_cleanup(self):
        for i in range(5):
            await self.client.post(
                "/api/snacks/clipboard/save",
                json={"content": f"item-{i}", "pinned": False},
            )
        cr = await self.client.post("/api/snacks/clipboard/cleanup", json={"max_items": 2, "max_days": 999})
        assert cr.status == 200

        lr = await self.client.get("/api/snacks/clipboard")
        data = await lr.json()
        assert data["count"] <= 2

    async def test_clear_history_keeps_pinned(self):
        keep = await self.client.post(
            "/api/snacks/clipboard/save",
            json={"content": "keep-me", "pinned": True},
        )
        assert keep.status == 201
        await self.client.post(
            "/api/snacks/clipboard/save",
            json={"content": "drop-me", "pinned": False},
        )

        clear = await self.client.post(
            "/api/snacks/clipboard/clear",
            json={"include_pinned": False},
        )
        assert clear.status == 200

        lr = await self.client.get("/api/snacks/clipboard")
        data = await lr.json()
        assert data["count"] == 1
        assert data["items"][0]["content"] == "keep-me"

    async def test_capture_without_source(self):
        self._clipboard_text = "auto captured"
        cap = await self.client.post("/api/snacks/clipboard/capture", json={})
        assert cap.status == 201


    async def test_clipboard_rejects_foreign_origin_and_host(self):
        response = await self.client.get(
            "/api/snacks/clipboard", headers={"Origin": "https://example.com"},
        )
        assert response.status == 403
        response = await self.client.get(
            "/api/snacks/clipboard", headers={"Host": "example.com"},
        )
        assert response.status == 403
        response = await self.client.get(
            "/api/snacks/clipboard", headers={"Origin": "https://localhost:5176"},
        )
        assert response.status == 200
        assert response.headers["Cache-Control"] == "no-store"

    async def test_repeated_capture_preserves_text_and_reuses_latest_item(self):
        self._clipboard_text = "\nline with spaces \n"
        first = await self.client.post("/api/snacks/clipboard/capture")
        second = await self.client.post("/api/snacks/clipboard/capture")
        assert first.status == second.status == 201
        first_item = await first.json()
        assert first_item["content"] == self._clipboard_text
        assert (await second.json())["id"] == first_item["id"]
        assert self._clipboard_text.strip() not in (self.tmp / "clipboard.jsonl").read_text()
