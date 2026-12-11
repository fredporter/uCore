"""Local Socials workspace manager backed by uSocialFeed's CLI."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
import signal
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp
import yaml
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
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _secret_segment(name: str) -> str:
    return name.upper().replace("-", "_")


def _secret_name(name: str) -> str:
    return f"USOCIAL_{_secret_segment(name)}_APP_ENCRYPTION_KEY"


def _api_key_name(name: str) -> str:
    return f"USOCIAL_{_secret_segment(name)}_COGSEND_API_KEY"


def _legacy_secret_name(name: str, suffix: str) -> str:
    """Pre-hardening lowercase key name, read-only fallback for migration."""
    return f"USOCIAL_{name.replace('-', '_')}_{suffix}"


def _workspace_secret(name: str, suffix: str, actor: str = "") -> str | None:
    """Read a workspace secret by suffix, migrating legacy names on read.

    Canonical names are uppercase (``USOCIAL_<NAME>_<SUFFIX>``). Keys saved
    before the naming fix used a lowercase workspace segment; when only the
    legacy name exists, copy it forward (persisted) and audit the migration
    so no credential is ever stranded under an unread name again.
    """
    store = get_store()
    canonical = f"USOCIAL_{_secret_segment(name)}_{suffix}"
    value = store.get(canonical, actor=actor) if actor else store.get(canonical)
    if value:
        return value
    legacy = _legacy_secret_name(name, suffix)
    if legacy == canonical:
        return None
    value = store.get(legacy, actor=actor) if actor else store.get(legacy)
    if value:
        store.set(canonical, value, actor="socials-workspace-migration")
        log.info("Migrated legacy workspace secret %s -> %s", legacy, canonical)
    return value


def _workspace_secrets(name: str) -> dict[str, bool]:
    """Presence flags for a workspace's secrets (values never leave the store)."""
    return {
        "encryption_key": bool(_workspace_secret(name, "APP_ENCRYPTION_KEY")),
        "cogsend_api_key": bool(_workspace_secret(name, "COGSEND_API_KEY")),
    }


def _capabilities(workspace: dict) -> dict[str, Any]:
    """Preset capability mount points for a workspace chassis.

    Each capability declares its owner, the secret it needs, and whether it
    is currently usable. The UI and schedulers gate on this instead of
    probing individual flags.
    """
    secrets = _workspace_secrets(workspace["name"])
    has_url = bool(workspace.get("url"))
    return {
        "cogsend": {
            "owner": "cogsend",
            "rest": has_url and secrets["cogsend_api_key"],
            "mcp": has_url and secrets["cogsend_api_key"],
            "endpoint": f"{workspace['url']}/api/mcp" if has_url else "",
            "secret": "cogsend_api_key",
        },
        "media_library": {
            "owner": "cloudflare-r2",
            "remote": has_url and secrets["cogsend_api_key"],
            "local_sync": secrets["encryption_key"],
            "secret": "cogsend_api_key",
        },
        "feed": {
            "owner": "usocial-vault",
            "indexed": True,
            "secret": None,
        },
        "scheduling": {
            "owner": "uflow",
            "ready": has_url and secrets["cogsend_api_key"],
            "secret": "cogsend_api_key",
        },
    }


def _url(value: object) -> str:
    return value.rstrip("/") if isinstance(value, str) and ORIGIN.fullmatch(value) else ""


def _https_url(value: object) -> str:
    if not isinstance(value, str):
        return ""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    return value if parsed.scheme == "https" and parsed.netloc else ""


def _profile(value: object) -> str:
    return value if isinstance(value, str) and PROFILE.fullmatch(value) else ""


def _vault_path(name: str, details: dict) -> Path:
    configured = details.get("vault")
    if isinstance(configured, str) and configured.strip():
        candidate = Path(configured).expanduser().resolve()
        roots = (settings.shared_vault_root.resolve(), settings.vault_root.resolve())
        if not any(candidate == root or root in candidate.parents for root in roots):
            raise web.HTTPBadRequest(text="Use a social vault under the user Vault or Shared documents.")
        return candidate
    folder = "social-feed-vault" if name == "fredporter" else f"{name}-social"
    return (settings.shared_vault_root / folder).resolve()


def _feed_settings(name: str, details: dict) -> dict[str, Any]:
    saved = details.get("feed")
    data = saved if isinstance(saved, dict) else {}
    title = str(data.get("title") or name.replace("-", " ").title()).strip()
    description = str(data.get("description") or "").strip()
    tags = data.get("tags")
    if not isinstance(tags, list):
        tags = []
    cta = data.get("cta")
    cta = cta if isinstance(cta, dict) else {}
    return {
        "title": title[:120],
        "description": description[:500],
        "language": str(data.get("language") or "en")[:16],
        "tags": [str(tag).strip()[:50] for tag in tags if str(tag).strip()][:20],
        "cta": {
            "label": str(cta.get("label") or "")[:80],
            "url": str(cta.get("url") or "")[:500],
        },
    }


def _workspace(directory: Path) -> dict | None:
    cfg = _read(directory / "wrangler.jsonc")
    account = cfg.get("account_id")
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        return None
    details = _read(directory / "desktop.json")
    vault = _vault_path(directory.name, details)
    secrets = _workspace_secrets(directory.name)
    workspace = {
        "name": directory.name,
        "account_id": account,
        "worker": cfg.get("name", ""),
        "url": _url(details.get("url")),
        "profile": _profile(details.get("profile")),
        "has_key": secrets["encryption_key"],
        "has_api_key": secrets["cogsend_api_key"],
        "vault": str(vault),
        "feed": _feed_settings(directory.name, details),
        "feed_url": f"/api/system/social/workspaces/{directory.name}/feed.json",
    }
    workspace["capabilities"] = _capabilities(workspace)
    return workspace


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
    checkout = settings.udos_root / "uSocial"
    if not (checkout / "package.json").is_file():
        raise web.HTTPServiceUnavailable(text="Install uSocial in the uDOS workspace first.")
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


def _media_tags(item: dict[str, Any]) -> list[str]:
    """Tags for a media-library entry, derived from its vault location."""
    tags = [str(item.get("area") or "library")]
    parts = [part for part in str(item.get("path") or "").split("/")[:-1] if part]
    tags.extend(parts)
    mime = str(item.get("mime") or "")
    if mime:
        tags.append(mime.split("/")[0])
    if item.get("synced"):
        tags.append("synced")
    return list(dict.fromkeys(tag for tag in tags if tag))


def _feed_media_entries(vault: Path, workspace: dict) -> list[dict[str, Any]]:
    """Media-library entries as feed items, so the workspace feed indexes
    and tags the content itself, not just the posts written about it."""
    entries = []
    for item in _local_media(vault, workspace["name"]):
        entries.append({
            "id": f"media:{item['sha256'][:16]}",
            "title": item["title"],
            "summary": item["path"],
            "content_text": item["path"],
            "tags": _media_tags(item),
            "date_published": None,
            "_usocial": {
                "workspace": workspace["name"],
                "status": "synced" if item["synced"] else "local",
                "kind": "media",
                "media": [item["path"]],
                "mime": item["mime"],
                "size": item["size"],
                "sha256": item["sha256"],
                "r2_key": item.get("r2_key") or "",
            },
        })
    return entries


def _write_indexes(vault: Path, workspace: dict, details: dict) -> None:
    index = vault / "index"
    index.mkdir(parents=True, exist_ok=True)
    feed = _feed_settings(workspace["name"], details)
    items = _feed_items(vault)
    defaults = feed["tags"]
    feed_json = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": feed["title"],
        "description": feed["description"],
        "language": feed["language"],
        "home_page_url": workspace["url"],
        "items": [{
            "id": item["id"],
            "title": item["title"],
            "summary": item["meta_description"],
            "content_text": item["body"],
            "tags": list(dict.fromkeys([*item["tags"], *defaults])),
            "date_published": item["date_published"],
            "_usocial": {
                "workspace": workspace["name"],
                "status": item["status"],
                "kind": "post",
                "cta": item["cta"],
                "media": item["media"],
            },
        } for item in items] + _feed_media_entries(vault, workspace),
        "_usocial": {
            "workspace": workspace["name"],
            "default_tags": feed["tags"],
            "default_cta": feed["cta"],
        },
    }
    (index / "feed.json").write_text(
        json.dumps(feed_json, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    lines = [
        f"# {feed['title']} feed",
        "",
        feed["description"] or "Social publication feed.",
        "",
    ]
    for item in items:
        lines.extend([
            f"## {item['title']}",
            "",
            item["meta_description"],
            "",
            f"- id: `{item['id']}`",
            f"- status: {item['status']}",
            f"- tags: {', '.join(item['tags']) or 'none'}",
            f"- CTA: {item['cta']['label'] or 'none'}"
            + (f" ({item['cta']['url']})" if item["cta"]["url"] else ""),
            "",
        ])
    (index / "feed.md").write_text("\n".join(lines), encoding="utf-8")


def _write_media_index(vault: Path, items: list[dict[str, Any]]) -> None:
    index = vault / "index"
    index.mkdir(parents=True, exist_ok=True)
    total = sum(int(item.get("size") or 0) for item in items)
    payload = {
        "schema": "https://udos.dev/schemas/social-media-index/1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "files": len(items),
        "bytes": total,
        "items": items,
    }
    (index / "media.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Media index",
        "",
        "| area | file | bytes | sha256 (first 16) | Cloudflare key |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for item in items:
        lines.append(
            f"| {item.get('area', '')} | `{item.get('path', '')}` | "
            f"{int(item.get('size') or 0):,} | "
            f"`{str(item.get('sha256') or '')[:16]}` | "
            f"`{item.get('r2_key') or 'not synced'}` |"
        )
    if not items:
        lines.append("| — | _nothing staged_ | 0 | — | — |")
    (index / "media.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _create_feed_item(vault: Path, body: dict[str, Any]) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()
    if not title or len(title) > 160:
        raise web.HTTPBadRequest(text="Feed item title is required and limited to 160 characters.")
    description = str(body.get("meta_description") or "").strip()
    if len(description) > 500:
        raise web.HTTPBadRequest(text="Meta description is limited to 500 characters.")
    content = str(body.get("body") or "").strip()
    tags = body.get("tags") or []
    media = body.get("media") or []
    if isinstance(tags, str):
        tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
    if not isinstance(tags, list) or not isinstance(media, list):
        raise web.HTTPBadRequest(text="Tags and media must be lists.")
    status = str(body.get("status") or "draft")
    if status not in {"draft", "ready", "scheduled", "published"}:
        raise web.HTTPBadRequest(text="Use draft, ready, scheduled, or published status.")
    item_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "post"
    frontmatter = {
        "id": item_id,
        "title": title,
        "meta_description": description,
        "tags": [str(tag).strip() for tag in tags[:20] if str(tag).strip()],
        "cta_label": str(body.get("cta_label") or "")[:80],
        "cta_url": str(body.get("cta_url") or "")[:500],
        "status": status,
        "media": [str(value)[:500] for value in media[:32]],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    cta_url = frontmatter["cta_url"]
    if cta_url and not _https_url(cta_url):
        raise web.HTTPBadRequest(text="CTA URL must be an absolute HTTPS URL.")
    feed_dir = vault / "feed"
    feed_dir.mkdir(parents=True, exist_ok=True)
    path = feed_dir / f"{item_id}-{slug}.md"
    rendered = yaml.safe_dump(
        frontmatter,
        sort_keys=False,
        allow_unicode=True,
    ).strip()
    path.write_text(f"---\n{rendered}\n---\n\n{content}\n", encoding="utf-8")
    return {"id": item_id, "path": path.relative_to(vault).as_posix()}


def _load_workspace(name: str) -> tuple[Path, dict, dict]:
    directory = _root() / name
    if not _valid_name(name) or directory.is_symlink():
        raise web.HTTPNotFound(text="Workspace not found.")
    workspace = _workspace(directory)
    if workspace is None:
        raise web.HTTPNotFound(text="Workspace not found.")
    details = _read(directory / "desktop.json")
    return directory, workspace, details


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _read_receipts(vault: Path) -> dict[str, dict]:
    path = vault / "index" / "media.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    items = data.get("items") if isinstance(data, dict) else []
    if not isinstance(items, list):
        return {}
    return {
        str(item.get("sha256")): item
        for item in items
        if isinstance(item, dict) and isinstance(item.get("sha256"), str)
    }


def _local_media(vault: Path, workspace_name: str) -> list[dict[str, Any]]:
    receipts = _read_receipts(vault)
    items = []
    for area in ("staging", "library"):
        root = vault / area
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or not path.is_file() or path.name.startswith("."):
                continue
            sha256 = _sha256(path)
            receipt = receipts.get(sha256, {})
            stat = path.stat()
            items.append({
                "id": sha256,
                "title": path.stem.replace("-", " ").replace("_", " ").strip().title(),
                "source": "local",
                "area": area,
                "path": path.relative_to(vault).as_posix(),
                "mime": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                "size": stat.st_size,
                "sha256": sha256,
                "modified": stat.st_mtime,
                "r2_key": receipt.get("r2_key", ""),
                "synced": bool(receipt.get("r2_key")),
                "preview_url": (
                    f"/api/system/social/workspaces/{workspace_name}/media/local/"
                    f"{sha256}/content"
                ),
            })
    return items


def _cogsend_key(workspace: dict, actor: str = "socials-workspace") -> str:
    """Read the workspace CogSend key from the secret store (audited, never returned)."""
    key = _workspace_secret(workspace["name"], "COGSEND_API_KEY", actor)
    if not key:
        raise web.HTTPBadRequest(
            text="Save a CogSend API key in Workspace settings first."
        )
    if not workspace["url"]:
        raise web.HTTPBadRequest(text="Save the workspace URL before calling CogSend.")
    return key


async def _cogsend_request(
    workspace: dict,
    method: str,
    path: str,
    *,
    actor: str = "socials-workspace",
    json_body: Any = None,
    form: aiohttp.FormData | None = None,
    timeout: float = 30,
) -> Any:
    """One authenticated CogSend REST call; the key never leaves this module."""
    key = _cogsend_key(workspace, actor)
    headers = {"Authorization": f"Bearer {key}"}
    try:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=timeout)
        ) as session:
            async with session.request(
                method,
                f"{workspace['url']}{path}",
                headers=headers,
                json=json_body,
                data=form,
            ) as response:
                text = await response.text()
                if not response.ok:
                    raise web.HTTPBadGateway(
                        text=f"CogSend {method} {path} failed ({response.status}): {text[:300]}"
                    )
                return json.loads(text) if text.strip() else {}
    except web.HTTPException:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
        raise web.HTTPBadGateway(
            text=f"Could not reach CogSend at {path}: {error}"
        ) from error


async def _cogsend_media(workspace: dict) -> tuple[list[dict[str, Any]], str]:
    if not _workspace_secret(workspace["name"], "COGSEND_API_KEY"):
        return [], "Save a CogSend API key in Workspace settings to view the Cloudflare media library."
    if not workspace["url"]:
        return [], "Save the workspace URL before loading the Cloudflare media library."
    payload = await _cogsend_request(workspace, "GET", "/api/media?limit=100")
    rows = payload.get("items") if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        rows = []
    return [{
        "id": str(row.get("storageKey") or ""),
        "title": str(row.get("altText") or row.get("storageKey") or "Untitled media"),
        "source": "cogsend",
        "storage_key": str(row.get("storageKey") or ""),
        "mime": str(row.get("mime") or "application/octet-stream"),
        "size": int(row.get("size") or 0),
        "width": row.get("width"),
        "height": row.get("height"),
        "alt_text": str(row.get("altText") or ""),
        "last_used_at": row.get("lastUsedAt"),
        "synced": True,
        "preview_url": (
            f"/api/system/social/workspaces/{workspace['name']}/media/"
            f"{quote(str(row.get('storageKey', '')), safe='')}/content"
        ),
    } for row in rows if isinstance(row, dict)], ""


def _feed_items(vault: Path) -> list[dict[str, Any]]:
    items = []
    for folder in ("feed", "manifests"):
        root = vault / folder
        if not root.exists():
            continue
        for path in sorted(root.glob("*.md"), reverse=True):
            if path.is_symlink():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            frontmatter: dict[str, Any] = {}
            body = text
            if text.startswith("---\n"):
                parts = text.split("---\n", 2)
                if len(parts) != 3:
                    continue
                _, raw, body = parts
                try:
                    parsed = yaml.safe_load(raw) or {}
                    if isinstance(parsed, dict):
                        frontmatter = parsed
                except yaml.YAMLError:
                    continue
            tags = frontmatter.get("tags")
            if isinstance(tags, str):
                tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
            if not isinstance(tags, list):
                tags = []
            stat = path.stat()
            items.append({
                "id": str(frontmatter.get("id") or path.stem),
                "path": path.relative_to(vault).as_posix(),
                "title": str(frontmatter.get("title") or path.stem),
                "meta_description": str(
                    frontmatter.get("meta_description") or frontmatter.get("description") or ""
                ),
                "tags": [str(tag) for tag in tags],
                "cta": {
                    "label": str(frontmatter.get("cta_label") or ""),
                    "url": str(frontmatter.get("cta_url") or ""),
                },
                "status": str(frontmatter.get("status") or "draft"),
                "body": body.strip(),
                "media": frontmatter.get("media") or [],
                "date_published": str(
                    frontmatter.get("published_at") or frontmatter.get("date") or ""
                ) or None,
                "updated": stat.st_mtime,
            })
    return items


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


async def workspace_media(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, details = _load_workspace(request.match_info["name"])
    local = _local_media(_vault_path(workspace["name"], details), workspace["name"])
    remote, warning = await _cogsend_media(workspace)
    return web.json_response(
        {"items": [*remote, *local], "warning": warning},
        headers={"Cache-Control": "no-store"},
    )


async def workspace_media_content(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, _ = _load_workspace(request.match_info["name"])
    storage_key = request.match_info["key"]
    if "/" in storage_key or "\\" in storage_key:
        raise web.HTTPBadRequest(text="Invalid CogSend media key.")
    key = _cogsend_key(workspace)
    timeout = aiohttp.ClientTimeout(total=30)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                f"{workspace['url']}/api/media/{storage_key}",
                headers={"Authorization": f"Bearer {key}"},
            ) as response:
                if not response.ok:
                    raise web.HTTPBadGateway(text="CogSend could not load this media item.")
                body = await response.read()
                content_type = response.headers.get(
                    "Content-Type", "application/octet-stream"
                )
    except aiohttp.ClientError as error:
        raise web.HTTPBadGateway(text=f"Could not load CogSend media: {error}") from error
    return web.Response(body=body, content_type=content_type)


def _draft_id(payload: Any) -> str:
    draft = payload.get("draft") if isinstance(payload, dict) else None
    if isinstance(draft, dict) and draft.get("id"):
        return str(draft["id"])
    if isinstance(payload, dict) and payload.get("id"):
        return str(payload["id"])
    raise web.HTTPBadGateway(text="CogSend did not return a draft id.")


def _connection_ids(body: dict) -> list[str]:
    raw = body.get("connection_ids") or body.get("connectionIds") or []
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    if not isinstance(raw, list):
        raise web.HTTPBadRequest(text="connection_ids must be a list.")
    ids = [str(value).strip() for value in raw if str(value).strip()]
    if not ids or len(ids) > 50:
        raise web.HTTPBadRequest(text="Select at least one connected account.")
    return ids


def _iso_run_at(body: dict) -> str:
    raw = str(body.get("run_at") or body.get("runAt") or "").strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise web.HTTPBadRequest(
            text="run_at must be an ISO 8601 timestamp."
        ) from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _record_evidence(task_id: Any, title: str, detail: str, refs: list[str]) -> None:
    """Best-effort uFlow evidence; scheduling must not fail because evidence did."""
    if not task_id or not isinstance(task_id, str):
        return
    try:
        from app.flow.task_evidence import EvidenceError, append

        append(
            task_id,
            kind="run",
            title=title,
            detail=detail,
            actor="cogsend-schedule",
            refs=refs,
            capabilities=["social.schedule"],
        )
    except Exception as error:  # noqa: BLE001 - evidence is advisory here
        if "EvidenceError" in type(error).__name__:
            log.warning("CogSend evidence skipped for task %s: %s", task_id, error)
        else:
            log.warning("CogSend evidence failed for task %s: %s", task_id, error)


def _write_manifest(vault: Path, record: dict[str, Any]) -> Path:
    manifests = vault / "manifests"
    manifests.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = manifests / f"{stamp}-{record.get('feed_id') or 'post'}.md"
    lines = [
        "---",
        yaml.safe_dump(record, sort_keys=False, allow_unicode=True).strip(),
        "---",
        "",
        f"# {record.get('title') or 'Social post'}",
        "",
        f"- workspace: {record.get('workspace')}",
        f"- CogSend draft: {record.get('draft_id')}",
        f"- scheduled for: {record.get('run_at')}",
        f"- deliveries: {', '.join(record.get('delivery_ids') or []) or 'none'}",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


async def _upload_local_media(
    workspace: dict, vault: Path, draft_id: str, refs: list[str]
) -> list[str]:
    """Upload vault files named by a feed item; CogSend keys are reused instead."""
    uploaded: list[str] = []
    inventory = {item["path"]: item for item in _local_media(vault, workspace["name"])}
    for ref in refs:
        if ref.startswith("social/") or "/" not in ref and ref not in inventory:
            continue
        item = inventory.get(ref)
        if item is None:
            continue
        path = vault / item["path"]
        form = aiohttp.FormData()
        form.add_field(
            "files",
            path.read_bytes(),
            filename=path.name,
            content_type=item["mime"],
        )
        form.add_field("segmentIndex", "0")
        await _cogsend_request(
            workspace,
            "POST",
            f"/api/drafts/{quote(draft_id, safe='')}/media",
            form=form,
            timeout=120,
        )
        uploaded.append(item["path"])
    return uploaded


async def _schedule_feed_item(
    workspace: dict, vault: Path, body: dict
) -> dict[str, Any]:
    """Create a CogSend draft from a vault feed item and schedule it."""
    feed_id = str(body.get("feed_id") or body.get("feedId") or "").strip()
    item = next((row for row in _feed_items(vault) if row["id"] == feed_id), None)
    if item is None:
        raise web.HTTPBadRequest(text="feed_id does not match a vault feed item.")
    connection_ids = _connection_ids(body)
    run_at = _iso_run_at(body)
    created = await _cogsend_request(
        workspace,
        "POST",
        "/api/drafts",
        json_body={
            "title": item["title"],
            "baseBody": item["body"],
            "selectedConnectionIds": connection_ids,
        },
    )
    draft_id = _draft_id(created)
    uploaded = await _upload_local_media(
        workspace, vault, draft_id, [str(ref) for ref in item["media"]]
    )
    scheduled = await _cogsend_request(
        workspace,
        "POST",
        f"/api/drafts/{quote(draft_id, safe='')}/schedule",
        json_body={"connectionIds": connection_ids, "runAt": run_at},
    )
    targets = scheduled.get("targets") if isinstance(scheduled, dict) else []
    delivery_ids = [
        str(target.get("id"))
        for target in (targets or [])
        if isinstance(target, dict) and target.get("id")
    ]
    record = {
        "workspace": workspace["name"],
        "feed_id": feed_id,
        "title": item["title"],
        "draft_id": draft_id,
        "run_at": run_at,
        "connection_ids": connection_ids,
        "delivery_ids": delivery_ids,
        "uploaded_media": uploaded,
        "task_id": str(body.get("task_id") or ""),
        "cronova_run": str(body.get("cronova_run") or ""),
        "scheduled_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest = _write_manifest(vault, record)
    record["manifest"] = manifest.relative_to(vault).as_posix()
    _record_evidence(
        body.get("task_id"),
        f"Scheduled CogSend draft {draft_id}",
        f"Feed {feed_id} scheduled for {run_at} on {len(delivery_ids)} account(s).",
        [f"cogsend:draft:{draft_id}", f"feed:{feed_id}"],
    )
    return record


async def workspace_local_media_content(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, details = _load_workspace(request.match_info["name"])
    sha256 = request.match_info["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise web.HTTPBadRequest(text="Invalid local media identifier.")
    vault = _vault_path(workspace["name"], details)
    item = next((
        row for row in _local_media(vault, workspace["name"])
        if row["sha256"] == sha256
    ), None)
    if item is None:
        raise web.HTTPNotFound(text="Local media item not found.")
    path = vault / item["path"]
    return web.Response(body=path.read_bytes(), content_type=item["mime"])


async def workspace_connections(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, _ = _load_workspace(request.match_info["name"])
    payload = await _cogsend_request(workspace, "GET", "/api/connections")
    return web.json_response(payload, headers={"Cache-Control": "no-store"})


async def workspace_queue(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, _ = _load_workspace(request.match_info["name"])
    limit = request.query.get("limit", "100")
    before = request.query.get("before", "")
    path = f"/api/queue?limit={quote(limit, safe='')}"
    if before:
        path += f"&before={quote(before, safe='')}"
    payload = await _cogsend_request(workspace, "GET", path)
    return web.json_response(payload, headers={"Cache-Control": "no-store"})


async def workspace_drafts(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, _ = _load_workspace(request.match_info["name"])
    limit = request.query.get("limit", "50")
    query = request.query.get("q", "")
    path = f"/api/drafts?limit={quote(limit, safe='')}"
    if query:
        path += f"&q={quote(query[:200], safe='')}"
    payload = await _cogsend_request(workspace, "GET", path)
    return web.json_response(payload, headers={"Cache-Control": "no-store"})


async def workspace_feed(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, details = _load_workspace(request.match_info["name"])
    vault = _vault_path(workspace["name"], details)
    feed = _feed_settings(workspace["name"], details)
    items = _feed_items(vault)
    media = _feed_media_entries(vault, workspace)
    _write_indexes(vault, workspace, details)
    tag_counts: dict[str, int] = {}
    for entry in [*items, *media]:
        for tag in entry["tags"]:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    return web.json_response(
        {
            "workspace": workspace,
            "feed": feed,
            "items": items,
            "media": media,
            "index": {
                "posts": len(items),
                "media": len(media),
                "tags": dict(sorted(tag_counts.items())),
            },
        },
        headers={"Cache-Control": "no-store"},
    )


async def workspace_feed_json(request: web.Request) -> web.Response:
    _local(request)
    _, workspace, details = _load_workspace(request.match_info["name"])
    feed = _feed_settings(workspace["name"], details)
    _write_indexes(_vault_path(workspace["name"], details), workspace, details)
    host = f"{request.scheme}://{request.host}"
    return web.json_response({
        "version": "https://jsonfeed.org/version/1.1",
        "title": feed["title"],
        "description": feed["description"],
        "language": feed["language"],
        "home_page_url": workspace["url"] or host,
        "feed_url": f"{host}/api/system/social/workspaces/{workspace['name']}/feed.json",
        "items": [{
            "id": item["id"],
            "title": item["title"],
            "summary": item["meta_description"],
            "content_text": item["body"],
            "tags": item["tags"],
            "date_published": item["date_published"],
            "_usocial": {
                "workspace": workspace["name"],
                "status": item["status"],
                "cta": item["cta"],
                "media": item["media"],
            },
        } for item in _feed_items(_vault_path(workspace["name"], details))],
        "_usocial": {
            "workspace": workspace["name"],
            "default_tags": feed["tags"],
            "default_cta": feed["cta"],
        },
    })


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
        workspace = _workspace(directory)
        if workspace:
            vault = _vault_path(name, _read(directory / "desktop.json"))
            for folder in ("staging", "library", "feed", "index", "manifests"):
                (vault / folder).mkdir(parents=True, exist_ok=True)
            _write_indexes(vault, workspace, _read(directory / "desktop.json"))
        return web.json_response(workspace, status=201)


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
            _save(details, {
                **_read(details),
                "url": _url(url),
                "profile": _profile(profile),
            })
        elif action == "feed-settings":
            feed = _feed_settings(name, {"feed": body.get("feed")})
            cta_url = feed["cta"]["url"]
            if cta_url and not _https_url(cta_url):
                raise web.HTTPBadRequest(text="CTA URL must be an absolute HTTPS URL.")
            _save(details, {**_read(details), "feed": feed})
            vault = _vault_path(name, _read(details))
            refreshed = _workspace(directory)
            if refreshed:
                _write_indexes(vault, refreshed, _read(details))
        elif action == "vault-settings":
            raw_vault = body.get("vault")
            if not isinstance(raw_vault, str):
                raise web.HTTPBadRequest(text="Enter a vault path.")
            candidate = _vault_path(name, {"vault": raw_vault})
            candidate.mkdir(parents=True, exist_ok=True)
            _save(details, {**_read(details), "vault": str(candidate)})
            refreshed = _workspace(directory)
            if refreshed:
                _write_indexes(candidate, refreshed, _read(details))
        elif action == "save-api-key":
            api_key = body.get("api_key")
            if not isinstance(api_key, str) or not 20 <= len(api_key.strip()) <= 500:
                raise web.HTTPBadRequest(text="Enter the CogSend personal API key.")
            store = get_store()
            store.set(_api_key_name(name), api_key.strip(), actor="socials-workspace")
            store.save()
        elif action == "feed-item":
            vault = _vault_path(name, _read(directory / "desktop.json"))
            _create_feed_item(vault, body)
            current_workspace = _workspace(directory)
            if current_workspace:
                _write_indexes(vault, current_workspace, _read(directory / "desktop.json"))
        elif action == "draft-create":
            payload = await _cogsend_request(
                workspace,
                "POST",
                "/api/drafts",
                json_body={
                    "title": str(body.get("title") or "")[:160],
                    "baseBody": str(body.get("body") or body.get("baseBody") or ""),
                    "selectedConnectionIds": _connection_ids(body)
                    if body.get("connection_ids") or body.get("connectionIds")
                    else [],
                },
            )
            return web.json_response(
                {"draft_id": _draft_id(payload), "cogsend": payload},
                headers={"Cache-Control": "no-store"},
            )
        elif action == "draft-schedule":
            draft_id = str(body.get("draft_id") or body.get("draftId") or "").strip()
            if not draft_id:
                raise web.HTTPBadRequest(text="draft_id is required.")
            payload = await _cogsend_request(
                workspace,
                "POST",
                f"/api/drafts/{quote(draft_id, safe='')}/schedule",
                json_body={
                    "connectionIds": _connection_ids(body),
                    "runAt": _iso_run_at(body),
                },
            )
            _record_evidence(
                body.get("task_id"),
                f"Scheduled CogSend draft {draft_id}",
                f"Scheduled for {body.get('run_at') or body.get('runAt')}.",
                [f"cogsend:draft:{draft_id}"],
            )
            return web.json_response(payload, headers={"Cache-Control": "no-store"})
        elif action == "feed-task":
            vault = _vault_path(name, _read(directory / "desktop.json"))
            feed_id = str(body.get("feed_id") or body.get("feedId") or "").strip()
            item = next((row for row in _feed_items(vault) if row["id"] == feed_id), None)
            if item is None:
                raise web.HTTPBadRequest(text="feed_id does not match a vault feed item.")
            run_at = _iso_run_at(body)
            connection_ids = _connection_ids(body)
            from app.flow.task_store import write_task_markdown
            from app.services.social_task_template import render_social_task

            rendered = render_social_task(
                title=item["title"],
                workspace=name,
                feed_id=feed_id,
                run_at=run_at,
                connection_ids=connection_ids,
            )
            # write_task_markdown re-renders frontmatter; pass the same fields
            # so the durable task carries workspace/feed/run_at metadata.
            written = write_task_markdown(
                title=item["title"],
                board=str(body.get("board") or "inbox"),
                status="todo",
                body=rendered.split("---\n", 2)[-1].strip(),
                source="usocial",
                source_id=feed_id,
                metadata={
                    "workspace": name,
                    "feed_id": feed_id,
                    "run_at": run_at,
                    "connection_ids": ", ".join(connection_ids),
                    "due": run_at,
                    "tags": ["social", name],
                    "capability": "social.schedule",
                },
            )
            _record_evidence(
                written.get("source_id") or feed_id,
                f"Created uFlow task for feed {feed_id}",
                f"Task {written.get('task')} scheduled for {run_at}.",
                [f"feed:{feed_id}", f"workspace:{name}"],
            )
            return web.json_response(
                {"task": written, "feed_id": feed_id, "run_at": run_at},
                headers={"Cache-Control": "no-store"},
            )
        elif action == "feed-schedule":
            vault = _vault_path(name, _read(directory / "desktop.json"))
            record = await _schedule_feed_item(workspace, vault, body)
            return web.json_response(record, headers={"Cache-Control": "no-store"})
        elif action == "media-reuse":
            draft_id = str(body.get("draft_id") or body.get("draftId") or "").strip()
            storage_key = str(body.get("storage_key") or body.get("storageKey") or "").strip()
            if not draft_id or not storage_key:
                raise web.HTTPBadRequest(text="draft_id and storage_key are required.")
            payload = await _cogsend_request(
                workspace,
                "POST",
                f"/api/drafts/{quote(draft_id, safe='')}/media/reuse",
                json_body={"storageKey": storage_key},
            )
            return web.json_response(payload, headers={"Cache-Control": "no-store"})
        elif action == "validate":
            payload = await _cogsend_request(
                workspace,
                "POST",
                "/api/validate",
                json_body={
                    "body": str(body.get("body") or body.get("baseBody") or ""),
                    "connectionIds": _connection_ids(body)
                    if body.get("connection_ids") or body.get("connectionIds")
                    else [],
                },
            )
            return web.json_response(payload, headers={"Cache-Control": "no-store"})
        elif action == "sync":
            vault = _vault_path(name, _read(directory / "desktop.json"))
            previous = _read_receipts(vault)
            inventory = _local_media(vault, workspace["name"])
            for item in inventory:
                receipt = previous.get(item["sha256"], {})
                if receipt.get("r2_key"):
                    item["r2_key"] = receipt["r2_key"]
                    item["synced"] = True
                    continue
                safe_name = re.sub(r"[^A-Za-z0-9._-]", "-", Path(item["path"]).name)
                key = f"social/{name}/{item['sha256']}/{safe_name}"
                try:
                    await _run(
                        name,
                        ("media:put", "--", str(vault / item["path"]), key),
                        workspace["profile"],
                    )
                except TimeoutError:
                    raise web.HTTPGatewayTimeout(
                        text="R2 sync timed out. Refresh the media library before retrying."
                    ) from None
                item["r2_key"] = key
                item["synced"] = True
            _write_media_index(vault, inventory)
            _write_indexes(vault, workspace, _read(directory / "desktop.json"))
        elif action == "save-key":
            key = body.get("key")
            if not isinstance(key, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", key):
                raise web.HTTPBadRequest(text="Enter a 64-character hexadecimal encryption key.")
            if workspace["has_key"]:
                raise web.HTTPConflict(text="This workspace already has an encryption key.")
            store = get_store()
            store.set(_secret_name(name), key, actor="socials-workspace")
        elif action == "remove":
            # Guarded removal: the caller must name the workspace back, and
            # the local record + its secrets go together. The vault and the
            # deployed Cloudflare resources are left untouched.
            if str(body.get("confirm") or "").strip() != name:
                raise web.HTTPBadRequest(
                    text="Send confirm with the exact workspace name to remove it."
                )
            store = get_store()
            for suffix in ("APP_ENCRYPTION_KEY", "COGSEND_API_KEY"):
                store.delete(f"USOCIAL_{_secret_segment(name)}_{suffix}",
                             actor="socials-workspace", persist=False)
                store.delete(_legacy_secret_name(name, suffix),
                             actor="socials-workspace", persist=False)
            store.save()
            shutil.rmtree(directory)
            log.info("Removed social workspace %s (record and secrets; vault kept)", name)
            return web.json_response({"removed": name, "vault_kept": workspace["vault"]})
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
                    _save(details, {
                        **_read(details),
                        "url": match[0],
                        "profile": workspace["profile"],
                    })
        else:
            raise web.HTTPNotFound(text="Unknown workspace operation.")
        return web.json_response(_workspace(directory))


def register_social_workspace_routes(app: web.Application) -> None:
    app[LOCK] = asyncio.Lock()
    app.router.add_get("/api/system/social/workspaces", list_workspaces)
    app.router.add_get("/api/system/social/workspaces/{name}/media", workspace_media)
    app.router.add_get(
        "/api/system/social/workspaces/{name}/media/local/{sha256}/content",
        workspace_local_media_content,
    )
    app.router.add_get(
        "/api/system/social/workspaces/{name}/media/{key}/content",
        workspace_media_content,
    )
    app.router.add_get("/api/system/social/workspaces/{name}/feed", workspace_feed)
    app.router.add_get("/api/system/social/workspaces/{name}/feed.json", workspace_feed_json)
    app.router.add_get(
        "/api/system/social/workspaces/{name}/connections", workspace_connections
    )
    app.router.add_get("/api/system/social/workspaces/{name}/queue", workspace_queue)
    app.router.add_get("/api/system/social/workspaces/{name}/drafts", workspace_drafts)
    app.router.add_post("/api/system/social/workspaces", create_workspace)
    app.router.add_post("/api/system/social/workspaces/{name}/{action}", manage_workspace)
