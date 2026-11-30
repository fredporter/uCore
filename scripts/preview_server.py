"""Preview host — serves one built frontend and proxies /api to a card backend.

Spawned by ``services/preview_registry.py`` for one card at a time:

    python scripts/preview_server.py --port 5301 --dist <frontend/dist> \
        --api http://127.0.0.1:5401

It binds 127.0.0.1 only, serves the built SPA with an index.html fallback, and
forwards ``/api/*`` unchanged so the app talks to the card's own backend on this
origin. Read-only: it never writes to the served tree.
"""
from __future__ import annotations

import argparse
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


def build_app(dist: Path, api: str) -> web.Application:
    root = dist.resolve()
    base = api.rstrip("/")

    async def proxy(request: web.Request) -> web.Response:
        data = await request.read()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
        try:
            async with ClientSession() as session:
                async with session.request(
                    request.method, f"{base}{request.path_qs}", data=data, headers=headers
                ) as upstream:
                    body = await upstream.read()
                    forwarded = {
                        k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP
                    }
                    return web.Response(status=upstream.status, body=body, headers=forwarded)
        except OSError as exc:
            return web.json_response({"error": f"card backend unreachable: {exc}"}, status=502)

    async def spa(request: web.Request) -> web.StreamResponse:
        tail = request.match_info.get("tail", "")
        candidate = (root / tail).resolve()
        if candidate.is_file() and str(candidate).startswith(str(root)):
            return web.FileResponse(candidate)
        return web.FileResponse(root / "index.html")

    app = web.Application()
    app.router.add_route("*", "/api/{tail:.*}", proxy)
    app.router.add_get("/{tail:.*}", spa)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--dist", required=True)
    parser.add_argument("--api", required=True)
    args = parser.parse_args()
    web.run_app(
        build_app(Path(args.dist), args.api),
        host="127.0.0.1",
        port=args.port,
        print=None,
    )


if __name__ == "__main__":
    main()
