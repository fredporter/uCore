"""Secret Store API — manage API keys and credentials through the UI.

The encrypted store is the single source of truth. Values are write-only
over HTTP: reads return masked metadata, never plaintext. Environment
variables may be *imported* into the store (one-way migration), but secrets
are never exported back to ``.env`` files or process environment.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from aiohttp import web

from app.secret.store import get_store

log = logging.getLogger("ucore.api.secrets")

PROVIDER_SECRET_KEYS = [
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "MISTRAL_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
    "GITHUB_TOKEN",
    "HUGGINGFACE_TOKEN",
    "REPLICATE_API_KEY",
    "COHERE_API_KEY",
    "AI21_API_KEY",
    "XAI_API_KEY",
    "TOGETHER_API_KEY",
    "PERPLEXITY_API_KEY",
    "FIREWORKS_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
    "UCORE_OLLAMA_MODEL",
    "UCORE_OLLAMA_FALLBACK_MODEL",
    # OAuth current + future-ready entries.
    "GITHUB_OAUTH_CLIENT_ID",
    "GITHUB_OAUTH_CLIENT_SECRET",
    "GOOGLE_OAUTH_CLIENT_ID",
    "GOOGLE_OAUTH_CLIENT_SECRET",
    "DISCORD_OAUTH_CLIENT_ID",
    "DISCORD_OAUTH_CLIENT_SECRET",
    "SLACK_OAUTH_CLIENT_ID",
    "SLACK_OAUTH_CLIENT_SECRET",
    "NOTION_OAUTH_CLIENT_ID",
    "NOTION_OAUTH_CLIENT_SECRET",
    "LINEAR_OAUTH_CLIENT_ID",
    "LINEAR_OAUTH_CLIENT_SECRET",
]


def _mask(value: str) -> str:
    if len(value) > 8:
        return value[:4] + "****" + value[-4:]
    return "****"


def _actor_from_request(request: web.Request) -> str:
    header_actor = request.headers.get("X-Actor", "").strip()
    if header_actor:
        return header_actor
    peer = request.remote or "unknown"
    return f"api:{peer}"


def _build_provider_matrix(store) -> list[dict]:
    """Provider secret status from the encrypted store only.

    Environment variables are reported as importable candidates (present in
    the process env but not yet in the store); their values are never
    returned. ``.env`` files are not read — the store is the only source.
    """
    known = set(PROVIDER_SECRET_KEYS)
    known.update(store._secrets.keys())
    known.update(k for k in os.environ.keys() if "_API_KEY" in k)
    known.update(k for k in os.environ.keys() if "_OAUTH_" in k)

    rows: list[dict] = []
    for name in sorted(known):
        store_val = store.get(name)
        env_val = os.environ.get(name)
        rows.append({
            "name": name,
            "present": bool(store_val),
            "missing": not bool(store_val),
            "source": "store" if store_val else "missing",
            "in_store": bool(store_val),
            "in_env": bool(env_val),
            "masked": _mask(store_val) if store_val else "",
        })
    return rows


async def handle_list_secrets(request: web.Request) -> web.Response:
    """GET /api/secrets — list all stored secrets (masked)."""
    store = get_store()
    secrets = store.list()
    return web.json_response({"secrets": secrets, "count": len(secrets)})


async def handle_get_secret(request: web.Request) -> web.Response:
    """GET /api/secrets/{name} — masked status only; values never leave the store."""
    name = request.match_info.get("name", "")
    store = get_store()
    value = store.get(name, actor=_actor_from_request(request))
    if value is None:
        return web.json_response(
            {"error": f"Secret '{name}' not found"},
            status=404,
        )
    return web.json_response({
        "name": name,
        "present": True,
        "masked": _mask(value),
    })


async def handle_set_secret(request: web.Request) -> web.Response:
    """POST /api/secrets/{name} — set a secret value.

    Body: {"value": "sk-or-v1-..."}
    """
    name = request.match_info.get("name", "")
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body"}, status=400)

    value = body.get("value", "").strip()
    if not value:
        return web.json_response({"error": "value is required"}, status=400)

    store = get_store()
    store.set(name, value, actor=_actor_from_request(request))
    store.save()

    return web.json_response({
        "name": name,
        "status": "saved",
        "masked": _mask(value),
    })


async def handle_delete_secret(request: web.Request) -> web.Response:
    """DELETE /api/secrets/{name} — delete a secret."""
    name = request.match_info.get("name", "")
    store = get_store()
    deleted = store.delete(name, actor=_actor_from_request(request))
    if not deleted:
        return web.json_response(
            {"error": f"Secret '{name}' not found"},
            status=404,
        )
    store.save()
    return web.json_response({"name": name, "status": "deleted"})


async def handle_list_env_vars(request: web.Request) -> web.Response:
    """GET /api/secrets/env — provider secret status from the store."""
    store = get_store()
    env_vars = _build_provider_matrix(store)
    return web.json_response({
        "env_vars": env_vars,
        "count": len(env_vars),
    })


async def handle_import_from_env(request: web.Request) -> web.Response:
    """POST /api/secrets/import-env.

    One-way migration: copy provider vars present in the process
    environment into the encrypted store. Values are never returned.
    """
    store = get_store()
    env_vars = _build_provider_matrix(store)

    imported: list[str] = []
    for item in env_vars:
        name = item["name"]
        if item["in_store"]:
            continue
        value = os.environ.get(name)
        if value:
            store.set(name, value, persist=False)
            imported.append(name)

    if imported:
        store.save()

    secrets = store.list()
    return web.json_response({
        "secrets": secrets,
        "count": len(secrets),
        "status": "imported",
        "imported_count": len(imported),
        "imported": imported,
    })


async def handle_secret_audit(request: web.Request) -> web.Response:
    """GET /api/secrets/audit — list recent secret audit events."""
    raw_limit = request.query.get("limit", "100")
    try:
        limit = max(1, min(int(raw_limit), 1000))
    except ValueError:
        limit = 100

    store = get_store()
    events = store.list_audit(limit=limit)
    return web.json_response({"events": events, "count": len(events)})


async def handle_sync_github(request: web.Request) -> web.Response:
    """POST /api/secrets/sync-github.

    Sync GitHub secret *names* and populate values from payload/env/store where
    available. GitHub does not expose secret plaintext values via CLI/API.
    """
    try:
        body = await request.json() if request.body_exists else {}
    except Exception:
        body = {}

    actor = _actor_from_request(request)
    repository = str(body.get("repository", "")).strip()
    supplied_values = body.get("secret_values")
    if not isinstance(supplied_values, dict):
        supplied_values = {}

    gh_path = shutil.which("gh")
    if not gh_path:
        return web.json_response(
            {"error": "gh CLI not found in PATH"},
            status=400,
        )

    cmd = [gh_path, "secret", "list", "--json", "name"]
    if repository:
        cmd.extend(["--repo", repository])

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception as exc:
        return web.json_response(
            {"error": f"gh execution failed: {exc}"},
            status=500,
        )

    if result.returncode != 0:
        return web.json_response(
            {
                "error": "gh secret list failed",
                "exit_code": result.returncode,
                "stderr": (result.stderr or "").strip(),
            },
            status=502,
        )

    try:
        rows = json.loads(result.stdout or "[]")
    except Exception as exc:
        return web.json_response(
            {"error": f"Invalid gh JSON output: {exc}"},
            status=502,
        )

    names: list[str] = []
    for row in rows:
        if isinstance(row, dict) and row.get("name"):
            names.append(str(row["name"]))

    store = get_store()
    imported: list[str] = []
    already_present: list[str] = []
    missing_values: list[str] = []

    for name in sorted(set(names)):
        if store.get(name, actor=actor):
            already_present.append(name)
            continue

        value = supplied_values.get(name) or os.environ.get(name)
        if value:
            store.set(name, str(value), actor=f"{actor}:github-sync")
            imported.append(name)
        else:
            missing_values.append(name)

    if imported:
        store.save()

    return web.json_response(
        {
            "status": "ok",
            "repository": repository or None,
            "listed_count": len(names),
            "imported_count": len(imported),
            "already_present_count": len(already_present),
            "missing_values_count": len(missing_values),
            "imported": imported,
            "already_present": already_present,
            "missing_values": missing_values,
            "note": (
                "GitHub secret plaintext values are not retrievable; "
                "import requires payload/env values."
            ),
        },
    )
