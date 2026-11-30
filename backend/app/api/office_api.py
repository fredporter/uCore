"""Editor actions for office files in the active user's Vault."""

import asyncio
from pathlib import Path
from urllib.parse import quote

from aiohttp import web

from app.services.library_index import EXCLUDE_DIRS
from app.services.office_files import DOCS, MAX_OFFICE_BYTES, SHEETS, SLIDES
from app.services.office_import import convert_office, to_marp
from app.services.workspace_files import _node, _root, _target

from .connections_api import profile


def _source(path):
    target = _target("user", path)
    if not target.is_file() or target.suffix.lower() not in SHEETS | DOCS | SLIDES:
        raise ValueError("Choose a supported file in the User Vault")
    if any(part.startswith(".") or part in EXCLUDE_DIRS or part == "Originals"
           for part in target.relative_to(_root("user")).parts):
        raise ValueError("Choose a visible file in the User Vault")
    return target


def _read_office_file(target):
    with target.open("rb") as stream:
        content = stream.read(MAX_OFFICE_BYTES + 1)
    if len(content) > MAX_OFFICE_BYTES:
        raise ValueError("Choose a file under 5 MB")
    return content


def _import(converter, target: Path, content, ext):
    if ext not in {".pptx", ".ppsx", ".ppx"}:
        content = convert_office(converter, target.name, content, "pptx")
    markdown = to_marp(content)
    output = target.with_name(f"{target.stem}.marp.md")
    try:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(markdown)
    except FileExistsError:
        if output.is_symlink() or not output.is_file():
            raise ValueError("The Markdown destination is unavailable")
    return _node(output, _root("user"), depth=0, max_depth=0)


async def handle_office_action(request):
    owner = profile(request)
    try:
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("path"), str):
            raise ValueError("Choose a file")
        action = body.get("action")
        if action not in ("import", "external"):
            raise ValueError("Choose an editor action")
        target = await asyncio.to_thread(_source, body["path"])
        ext = target.suffix.lower()
        if action == "import":
            if ext not in SLIDES:
                raise ValueError("Choose a presentation to import")
            if ext in {".gslides", ".slides"}:
                raise ValueError("Export the deck as PowerPoint in Google Slides, then import that local file")
            content = await asyncio.to_thread(_read_office_file, target)
            result = await asyncio.to_thread(_import, request.app.get("office_converter"), target, content, ext)
            return web.json_response(result)
        opener = request.app.get("google_office_open")
        if not opener:
            return web.json_response({"error": "Enable the uCoreGoo extension to use Google editors"}, status=503)
        editor = "spreadsheets" if ext in SHEETS else "presentation" if ext in SLIDES else "document"
        from app.services.connections.store import CollectionStore

        accounts = [
            row["health"]["account"] for row in CollectionStore().connections(owner)
            if row["provider"] == "google" and row["health"].get("account")
        ]
        content = (
            await asyncio.to_thread(_read_office_file, target)
            if ext in {".gdoc", ".gsheet", ".gslides", ".sheets", ".slides"} else b""
        )
        url = opener(target, content, editor, accounts[0] if len(accounts) == 1 else "")
        return web.json_response({"url": url})
    except PermissionError as exc:
        return web.json_response({"error": str(exc)}, status=403)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except (TimeoutError, OSError, RuntimeError) as exc:
        return web.json_response({"error": str(exc) if isinstance(exc, RuntimeError) else "The editor service could not complete the request"}, status=502)


async def handle_office_download(request):
    profile(request)
    try:
        target = await asyncio.to_thread(_source, request.query.get("path", ""))
    except (ValueError, OSError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.FileResponse(
        target,
        headers={"Content-Type": "application/octet-stream", "Content-Disposition": f"attachment; filename*=UTF-8''{quote(target.name)}",
                 "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


async def handle_office_handoff(request):
    owner = profile(request)
    provider, discover = request.app.get("office_handoff", ("", lambda: None))
    root = discover()
    if request.method == "GET":
        return web.json_response({"provider": provider, "configured": bool(root)})
    if not root:
        return web.json_response({"error": "Configure a local synced folder first"}, status=409)
    try:
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("path"), str):
            raise ValueError("Enter the source path in the synced folder")
        action = body.get("action")
        if action not in {"intake", "publish"}:
            raise ValueError("Choose Intake or Publish")
        from app.services.office_handoff import exchange

        async with request.app["office_handoff_lock"]:
            result = await asyncio.to_thread(
                exchange, root, provider, owner, body["path"], action, request.app.get("office_converter")
            )
        return web.json_response(result)
    except (ValueError, OSError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
