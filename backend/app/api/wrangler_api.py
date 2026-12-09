"""Local Socials workspace manager backed by uSocialFeed's CLI."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import signal
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from app.core.settings import settings
from app.secret.store import get_store

log = logging.getLogger(__name__)
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
ACCOUNT = re.compile(r"[0-9a-f]{32}")
PROFILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
ORIGIN = re.compile(r"https://[a-zA-Z0-9.-]+/?")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
LOCK = web.AppKey("socials_workspace_lock", asyncio.Lock)
COMMANDS = {
    "validate": ("deploy", "--", "--dry-run"),
    "deploy": ("deploy",),
    "migrate": ("d1:migrate",),
    "push-secrets": ("secrets:push",),
}


def _local(request: web.Request) -> None:
    loopback = {"localhost", "127.0.0.1", "::1"}
    origin = request.headers.get("Origin")
    try:
        host = urlsplit(f"//{request.host}").hostname
        origin_url = urlsplit(origin) if origin is not None else None
    except ValueError:
        raise web.HTTPForbidden(text="Open Socials on the local uCore desktop.") from None
    if (
        request.remote not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
        or host not in loopback
        or (origin_url is not None and (
            origin_url.hostname not in loopback or origin_url.scheme not in {"http", "https"}
        ))
    ):
        raise web.HTTPForbidden(text="Open Socials on the local uCore desktop.")


def _valid_name(name: str) -> bool:
    return len(name) <= 32 and NAME.fullmatch(name) is not None


def _root() -> Path:
    return settings.udos_home / "usocialfeed" / "workspaces"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _secret_name(name: str) -> str:
    return f"USOCIAL_{name.replace('-', '_')}_APP_ENCRYPTION_KEY"


def _url(value: object) -> str:
    return value.rstrip("/") if isinstance(value, str) and ORIGIN.fullmatch(value) else ""


def _profile(value: object) -> str:
    return value if isinstance(value, str) and PROFILE.fullmatch(value) else ""


def _workspace(directory: Path) -> dict | None:
    cfg = _read(directory / "wrangler.jsonc")
    account = cfg.get("account_id")
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        return None
    details = _read(directory / "desktop.json")
    return {
        "name": directory.name,
        "account_id": account,
        "worker": cfg.get("name", ""),
        "url": _url(details.get("url")),
        "profile": _profile(details.get("profile")),
        "has_key": bool(get_store().get(_secret_name(directory.name))),
    }


async def _body(request: web.Request) -> dict:
    _local(request)
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType(text="Expected application/json.")
    try:
        body = await request.json()
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid JSON.") from None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Expected a JSON object.")
    return body


async def _run(name: str, task: tuple[str, ...], profile: str = "") -> str:
    # The macOS menu launcher inherits launchd's system-only PATH.
    tool_path = os.pathsep.join(
        (os.environ.get("PATH", os.defpath), "/opt/homebrew/bin", "/usr/local/bin")
    )
    npm = shutil.which("npm", path=tool_path)
    if npm is None or shutil.which("node", path=tool_path) is None:
        raise web.HTTPServiceUnavailable(text="Install Node and npm on this Mac first.")
    checkout = settings.udos_root / "uSocialFeed"
    if not (checkout / "package.json").is_file():
        raise web.HTTPServiceUnavailable(text="Install uSocialFeed in the uDOS workspace first.")
    env = {
        **os.environ,
        "PATH": tool_path,
        "UDOS_HOME": str(settings.udos_home),
        "USOCIAL_WORKSPACE": name,
        "CI": "true",
        "WRANGLER_SEND_METRICS": "false",
    }
    if profile:
        env["WRANGLER_PROFILE"] = profile
    try:
        process = await asyncio.create_subprocess_exec(
            npm, "run", *task,
            cwd=checkout,
            env=env,
            start_new_session=True,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except OSError:
        raise web.HTTPServiceUnavailable(text="Could not start npm for uSocialFeed.") from None
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=300)
    except (TimeoutError, asyncio.CancelledError):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await process.wait()
        raise
    if process.returncode:
        log.warning("Socials workspace %s: %s exited %s", name, task[0], process.returncode)
        raise web.HTTPBadGateway(
            text=f"{task[0]} failed. Check Wrangler credentials and account access, "
                 "then run the same operation from uSocialFeed in Terminal for details.",
        )
    return ANSI.sub("", output.decode(errors="replace"))


async def list_workspaces(request: web.Request) -> web.Response:
    _local(request)
    workspaces = [
        workspace
        for path in sorted(_root().glob("*"))
        if not path.is_symlink() and _valid_name(path.name)
        and (workspace := _workspace(path)) is not None
    ]
    return web.json_response(
        {"workspaces": workspaces}, headers={"Cache-Control": "no-store"}
    )


async def create_workspace(request: web.Request) -> web.Response:
    body = await _body(request)
    name, account = body.get("name"), body.get("account_id")
    if not isinstance(name, str) or not _valid_name(name):
        raise web.HTTPBadRequest(text="Use 1–32 lowercase letters, digits and single hyphens. Start with a letter.")
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        raise web.HTTPBadRequest(text="Enter the 32-character Cloudflare Account ID.")
    async with request.app[LOCK]:
        directory = _root() / name
        if directory.exists() or directory.is_symlink():
            raise web.HTTPConflict(text="This workspace already exists.")
        try:
            await _run(name, ("workspace:init", "--", name, account))
        except TimeoutError:
            raise web.HTTPGatewayTimeout(text="Workspace setup timed out. Refresh before retrying.") from None
        return web.json_response(_workspace(directory), status=201)


async def manage_workspace(request: web.Request) -> web.Response:
    body = await _body(request)
    name, action = request.match_info["name"], request.match_info["action"]
    directory = _root() / name
    if not _valid_name(name) or directory.is_symlink():
        raise web.HTTPNotFound(text="Workspace not found.")
    lock = request.app[LOCK]
    if lock.locked():
        raise web.HTTPConflict(text="Wait for the current Socials operation to finish.")
    async with lock:
        workspace = _workspace(directory)
        if workspace is None:
            raise web.HTTPNotFound(text="Workspace not found.")
        details = directory / "desktop.json"
        if action == "settings":
            url, profile = body.get("url", ""), body.get("profile", "")
            if (url and not _url(url)) or (profile and not _profile(profile)):
                raise web.HTTPBadRequest(text="Enter an HTTPS origin and a valid Wrangler profile name.")
            _save(details, {"url": _url(url), "profile": _profile(profile)})
        elif action == "save-key":
            key = body.get("key")
            if not isinstance(key, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", key):
                raise web.HTTPBadRequest(text="Enter a 64-character hexadecimal encryption key.")
            if workspace["has_key"]:
                raise web.HTTPConflict(text="This workspace already has an encryption key.")
            store = get_store()
            store.set(_secret_name(name), key, actor="socials-workspace")
            store.save()
        elif action in COMMANDS:
            if action == "push-secrets" and not workspace["has_key"]:
                raise web.HTTPBadRequest(text="Save the workspace encryption key first.")
            try:
                output = await _run(name, COMMANDS[action], workspace["profile"])
            except TimeoutError:
                raise web.HTTPGatewayTimeout(text="Wrangler timed out. Check the workspace in Cloudflare before retrying.") from None
            if action == "deploy" and not workspace["url"]:
                worker = re.escape(str(workspace["worker"]))
                match = re.search(rf"https://{worker}\.[a-z0-9-]+\.workers\.dev\b", output)
                if match:
                    _save(details, {"url": match[0], "profile": workspace["profile"]})
        else:
            raise web.HTTPNotFound(text="Unknown workspace operation.")
        return web.json_response(_workspace(directory))


def register_social_workspace_routes(app: web.Application) -> None:
    app[LOCK] = asyncio.Lock()
    app.router.add_get("/api/system/social/workspaces", list_workspaces)
    app.router.add_post("/api/system/social/workspaces", create_workspace)
    app.router.add_post("/api/system/social/workspaces/{name}/{action}", manage_workspace)
