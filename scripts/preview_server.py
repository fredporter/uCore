"""Preview host — serves one built frontend and proxies /api to a card backend.

Spawned by ``services/preview_registry.py`` for one card at a time:

    python scripts/preview_server.py --port 5301 --dist <frontend/dist> \
        --api http://127.0.0.1:5401

It binds 127.0.0.1 only, serves the built SPA with an index.html fallback, and
forwards ``/api/*`` unchanged so the app talks to the card's own backend on this
origin. Read-only: it never writes to the served tree.

Not every repository is a uCore-shaped app. Two knobs keep the host honest for
the others:

* ``--api`` may be omitted, for a repository with no web backend. ``/api/*`` then
  answers 404 with a JSON reason instead of proxying.
* ``--index`` names the entry document relative to ``--dist`` (``demo/index.html``
  for a bundle demo that loads ``../dist/index.global.js``). ``/`` redirects there.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from aiohttp import ClientSession, web

HOP_BY_HOP = {
    "connection",
    "content-encoding",
    "content-length",
    "host",
    "keep-alive",
    "transfer-encoding",
}


# The preview and its parent run on different origins. Accept appearance
# messages from the embedding window only and leave standalone visits alone.
THEME_BRIDGE = """
<style>
html[data-ucore-preview-theme] .global-toolbar__theme-toggle { display: none !important; }
</style>
<script>
(() => {
  if (window.parent === window) return;
  const root = document.documentElement;
  let theme;
  function applyTheme() {
    if (root.dataset.theme !== theme) root.dataset.theme = theme;
    root.style.colorScheme = theme;
  }
  window.addEventListener('message', (event) => {
    if (event.source !== window.parent || event.data?.type !== 'ucore:preview-theme') return;
    const next = event.data.theme;
    if (next !== 'light' && next !== 'dark') return;
    if (!theme) {
      root.dataset.ucorePreviewTheme = '';
      new MutationObserver(applyTheme).observe(root, {
        attributes: true, attributeFilter: ['data-theme']
      });
    }
    theme = next;
    applyTheme();
  });
})();
</script>
"""


def build_app(dist: Path, api: str = "", index: str = "index.html") -> web.Application:
    root = dist.resolve()
    base = api.rstrip("/")
    entry = index.strip("/") or "index.html"

    async def proxy(request: web.Request) -> web.Response:
        if not base:
            return web.json_response(
                {"error": "this preview has no card backend"}, status=404
            )
        data = await request.read()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
        try:
            async with (
                ClientSession() as session,
                session.request(
                    request.method, f"{base}{request.path_qs}", data=data, headers=headers
                ) as upstream,
            ):
                body = await upstream.read()
                forwarded = {
                    k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP
                }
                return web.Response(status=upstream.status, body=body, headers=forwarded)
        except OSError as exc:
            return web.json_response({"error": f"card backend unreachable: {exc}"}, status=502)

    def serve(candidate: Path) -> web.StreamResponse:
        if candidate.suffix.lower() != ".html":
            return web.FileResponse(candidate)
        if not candidate.is_file():
            raise web.HTTPNotFound()
        page = candidate.read_text(encoding="utf-8")
        head = re.search(r"<head(?:\s[^>]*)?>", page, re.IGNORECASE)
        offset = head.end() if head else len(page)
        return web.Response(
            text=page[:offset] + THEME_BRIDGE + page[offset:],
            content_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    async def root_redirect(request: web.Request) -> web.StreamResponse:
        if entry == "index.html":
            return serve(root / "index.html")
        raise web.HTTPFound(f"/{entry}")

    async def spa(request: web.Request) -> web.StreamResponse:
        tail = request.match_info.get("tail", "")
        parts = [part for part in tail.split("/") if part]
        # A repository-root shell makes the whole checkout the document root, so
        # refuse what a static server should never hand out.
        if any(part.startswith(".") or part == "node_modules" for part in parts):
            raise web.HTTPNotFound()
        candidate = root / tail
        # Reject traversal written as "..". Symlinks inside the tree are the
        # repository's own build output (pnpm style dist links), so they are
        # served rather than mistaken for an escape.
        try:
            candidate.relative_to(root)
        except ValueError:
            raise web.HTTPNotFound() from None
        if candidate.is_file():
            return serve(candidate)
        return serve(root / entry)

    app = web.Application()
    app.router.add_route("*", "/api/{tail:.*}", proxy)
    app.router.add_get("/", root_redirect)
    app.router.add_get("/{tail:.*}", spa)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--dist", required=True)
    parser.add_argument("--api", default="", help="card backend origin; omit for a static preview")
    parser.add_argument("--index", default="index.html", help="entry document under --dist")
    args = parser.parse_args()
    web.run_app(
        build_app(Path(args.dist), args.api, args.index),
        host="127.0.0.1",
        port=args.port,
        print=None,
    )


if __name__ == "__main__":
    main()
