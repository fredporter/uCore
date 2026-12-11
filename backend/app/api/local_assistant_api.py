"""Authenticated local assistant management; no arbitrary installer commands."""
from __future__ import annotations

import asyncio
import json

import httpx
from aiohttp import web

from app.api.connections_api import profile
from app.extensions.adapters.ucode_runtime_adapter import _resolve_callable
from app.services import assistant_profile
from app.services import local_assistant as service
from app.services.identity import get_full_identity


def active_assistant_profile(request, capability="edit_preferences"):
    identity = get_full_identity()
    owner = profile(request, identity=identity)
    capabilities = assistant_profile.assistant_capabilities(identity)
    if not capabilities[capability]:
        raise web.HTTPForbidden(text="Your active profile does not have this OK Assistant capability.")
    return owner, capabilities


async def settings(request):
    owner, capabilities = active_assistant_profile(request)
    value = assistant_profile.preferences(owner)
    if not capabilities["local_models"]:
        value.update(chat_mode="offline", model="")
    return web.json_response({"preferences": value, "capabilities": capabilities})


async def update_settings(request):
    owner, capabilities = active_assistant_profile(request)
    value = await read_body(request)
    mode = value.get("chat_mode")
    verbose = value.get("verbose")
    model = value.get("model")
    if mode not in ("offline", "ollama") or type(verbose) is not bool or not isinstance(model, str):
        raise web.HTTPBadRequest(text="Choose a chat mode, a reply detail setting and a model preference.")
    if (model or mode == "ollama") and not capabilities["local_models"]:
        raise web.HTTPForbidden(text="Your active profile can use offline input.")
    if len(model) > 161 or (model and not service.is_local_chat({"name": model})):
        raise web.HTTPBadRequest(text="Choose a local chat model.")
    value = {"chat_mode": mode, "verbose": verbose, "model": model}
    assistant_profile.save_preferences(owner, value)
    return web.json_response({"preferences": value, "capabilities": capabilities})


async def library(request):
    active_assistant_profile(request, "local_models")
    try:
        state = await service.inventory()
    except (httpx.HTTPError, ValueError) as exc:
        return web.json_response({"online": False, "models": [], "library": [], "error": str(exc)}, status=503)

    if request.query.get("runtime") == "1":
        try:
            running = await service.running_models()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            running = None
        await service.model_health(state["models"])
        for model in state["models"]:
            model["running"] = None if running is None else model["name"] in running
    return web.json_response(state)


async def remove(request):
    owner, _ = active_assistant_profile(request, "manage_models")
    value = await read_body(request)
    name = value.get("model")
    if value.get("confirm") is not True or not isinstance(name, str) or not name:
        raise web.HTTPBadRequest(text="Confirm the installed model to remove")
    try:
        await service.remove_model(name)
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    except httpx.HTTPError:
        raise web.HTTPServiceUnavailable(text="Ollama could not remove the model") from None
    preferences = assistant_profile.preferences(owner)
    if preferences["model"] == name:
        assistant_profile.save_preferences(owner, {**preferences, "model": "", "chat_mode": "offline"})
    return web.json_response({"removed": name})


async def read_body(request):
    try:
        value = await request.json()
    except ValueError:
        raise web.HTTPBadRequest(text="Expected JSON") from None
    if not isinstance(value, dict):
        raise web.HTTPBadRequest(text="Expected an object")
    return value


def _download_queue(request):
    from app.services.model_download_jobs import get_queue

    try:
        queue = request.app.get("model_download_queue")
    except Exception:  # noqa: BLE001 - mocked requests in tests
        queue = None
    return queue or get_queue()


async def pull_job_create(request):
    """POST /api/assistant/models/pull — durable job (202 + job_id). D2 assumed approved."""
    active_assistant_profile(request, "manage_models")
    value = await read_body(request)
    name = value.get("model")
    if value.get("confirm") is not True:
        raise web.HTTPBadRequest(text="Choose and confirm a curated model download first")
    try:
        service.validate_model_reference(name)
        service.local_url()
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    mission_id = value.get("mission_id")
    if mission_id is not None:
        if not isinstance(mission_id, str) or not mission_id.strip():
            raise web.HTTPBadRequest(text="Invalid mission ID")
        mission_id = mission_id.strip()
        try:
            import uuid

            uuid.UUID(mission_id)
        except ValueError:
            raise web.HTTPBadRequest(text="Invalid mission ID") from None
    try:
        job = await _download_queue(request).enqueue(
            str(name), pack_id=value.get("pack_id") or None, mission_id=mission_id
        )
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    return web.json_response({**job, "job_id": job["id"]}, status=202)


async def pull_job_status(request):
    active_assistant_profile(request, "local_models")
    job = _download_queue(request).get(request.match_info["job_id"])
    if job is None:
        raise web.HTTPNotFound(text="Download job not found")
    return web.json_response(job)


async def pull_job_list(request):
    active_assistant_profile(request, "local_models")
    active = request.query.get("active") in ("1", "true")
    mission_id = (request.query.get("mission_id") or "").strip() or None
    return web.json_response({
        "jobs": _download_queue(request).list_jobs(active_only=active, mission_id=mission_id)
    })


async def pull_job_cancel(request):
    active_assistant_profile(request, "manage_models")
    try:
        job = await _download_queue(request).cancel(request.match_info["job_id"])
    except KeyError:
        raise web.HTTPNotFound(text="Download job not found") from None
    return web.json_response(job)


async def pull(request):
    """Deprecated NDJSON stream alias; kept one release for existing clients (D2)."""
    active_assistant_profile(request, "manage_models")
    value = await read_body(request)
    name = value.get("model")
    if value.get("confirm") is not True:
        raise web.HTTPBadRequest(text="Choose and confirm a curated model download first")
    try:
        service.validate_model_reference(name)
        service.local_url()
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    response = web.StreamResponse(headers={"Content-Type": "application/x-ndjson", "Cache-Control": "no-store", "X-Accel-Buffering": "no", "Deprecation": "true", "Link": '</api/assistant/models/pull>; rel="successor-version"'})
    await response.prepare(request)
    try:
        async for line in service.pull_events(name):
            await response.write((line + "\n").encode())
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        await response.write((json.dumps({"error": str(exc)}) + "\n").encode())
    except (ConnectionResetError, asyncio.CancelledError):
        # Disconnect stops this observer; Ollama may retain partial blobs.
        raise
    await response.write_eof()
    return response


async def model_snack(request):
    active_assistant_profile(request, "manage_models")
    value = await read_body(request)
    if value.get("confirm") is not True:
        raise web.HTTPBadRequest(text="Confirm the models to pull or update")
    response = web.StreamResponse(headers={
        "Content-Type": "application/x-ndjson", "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })
    await response.prepare(request)
    try:
        async for event in service.maintain_models(request.match_info["action"], value.get("models")):
            await response.write((json.dumps(event) + "\n").encode())
    except ConnectionResetError:
        return response
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        await response.write((json.dumps({"error": str(exc)}) + "\n").encode())
    await response.write_eof()
    return response


def _roundtable_queue(request):
    from app.services.roundtable_jobs import get_queue

    try:
        queue = request.app.get("roundtable_queue")
    except Exception:  # noqa: BLE001 - mocked requests in tests
        queue = None
    return queue or get_queue()


def _validated_mission_id(value) -> str | None:
    mission_id = value.get("mission_id")
    if mission_id is None:
        return None
    if not isinstance(mission_id, str) or not mission_id.strip():
        raise web.HTTPBadRequest(text="Invalid mission ID")
    mission_id = mission_id.strip()
    import uuid

    try:
        uuid.UUID(mission_id)
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid mission ID") from None
    return mission_id


async def roundtable_job_create(request):
    """POST /api/assistant/roundtable — durable job (202 + job_id)."""
    owner, _ = active_assistant_profile(request, "local_models")
    value = await read_body(request)
    goal = value.get("goal")
    purpose = value.get("purpose", "project")
    material = value.get("material", "")
    sources = value.get("sources")
    research_job_ids = value.get("research_job_ids")
    if not isinstance(goal, str) or not isinstance(purpose, str) or not isinstance(material, str):
        raise web.HTTPBadRequest(
            text="Enter a goal under 1,000 characters and selected material under 12,000 characters"
        )
    if sources is not None and not isinstance(sources, list):
        raise web.HTTPBadRequest(text="Sources must be labelled documents")
    if research_job_ids is not None and (
        not isinstance(research_job_ids, list)
        or any(not isinstance(item, str) or not item.strip() for item in research_job_ids)
    ):
        raise web.HTTPBadRequest(text="research_job_ids must be a list of research job IDs")
    mission_id = _validated_mission_id(value)
    model = value.get("model") or assistant_profile.preferences(owner)["model"]
    if model is not None and not isinstance(model, str):
        raise web.HTTPBadRequest(text="Choose an installed local chat model")
    try:
        job = await _roundtable_queue(request).enqueue(
            goal=goal, purpose=purpose, model=str(model or ""),
            material=material, sources=sources,
            research_job_ids=research_job_ids, mission_id=mission_id,
        )
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    except httpx.HTTPError as exc:
        raise web.HTTPServiceUnavailable(text=f"Local assistant unavailable: {exc}") from None
    return web.json_response({**job, "job_id": job["id"]}, status=202)


async def roundtable_job_status(request):
    active_assistant_profile(request, "local_models")
    job = _roundtable_queue(request).get(request.match_info["job_id"])
    if job is None:
        raise web.HTTPNotFound(text="Roundtable job not found")
    return web.json_response(job)


async def roundtable_job_list(request):
    active_assistant_profile(request, "local_models")
    active = request.query.get("active") in ("1", "true")
    mission_id = (request.query.get("mission_id") or "").strip() or None
    return web.json_response({
        "jobs": _roundtable_queue(request).list_jobs(active_only=active, mission_id=mission_id)
    })


async def roundtable_job_cancel(request):
    active_assistant_profile(request, "local_models")
    try:
        job = await _roundtable_queue(request).cancel(request.match_info["job_id"])
    except KeyError:
        raise web.HTTPNotFound(text="Roundtable job not found") from None
    return web.json_response(job)


async def roundtable_job_retry(request):
    active_assistant_profile(request, "local_models")
    try:
        job = await _roundtable_queue(request).retry(request.match_info["job_id"])
    except KeyError:
        raise web.HTTPNotFound(text="Roundtable job not found") from None
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    return web.json_response(job)


async def chat(request):
    # Chat itself needs only local input (K09): guests/signed-out callers
    # may use offline input, but model use still requires local_models
    # below. Preference *edits* stay gated on edit_preferences.
    owner, capabilities = active_assistant_profile(request, "local_input")
    value = await read_body(request)
    preferences = assistant_profile.preferences(owner)
    specialist = str(value.get("specialist") or "").strip().lower()
    if specialist and specialist not in service.SPECIALISTS:
        raise web.HTTPBadRequest(text=f"Unknown assistant specialist: {specialist}")
    try:
        messages = service.validate_messages(value.get("messages"))
        requested_model = str(value.get("model") or preferences["model"]).strip()
        if (preferences["chat_mode"] == "ollama" or specialist) and capabilities["local_models"]:
            return web.json_response(await service.chat(messages, model=requested_model, specialist=specialist))
        reply = _resolve_callable("ucode_runtime.offline_assistant.reply")
        if reply is None:
            raise web.HTTPServiceUnavailable(text="The uCode offline input runtime is unavailable.")
        content = reply(messages[-1]["content"], verbose=preferences["verbose"])
        return web.json_response({"content": content, "mode": "offline", "model": None, "specialist": specialist or None})
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc)) from None
    except (httpx.TimeoutException, TimeoutError):
        raise web.HTTPGatewayTimeout(text="The local assistant timed out. Check the local service and try again.")
    except (httpx.HTTPError, OSError):
        raise web.HTTPServiceUnavailable(text="Ollama is unavailable. Check the local service.") from None


def register(app):
    app.router.add_get("/api/assistant/settings", settings)
    app.router.add_post("/api/assistant/settings", update_settings)
    app.router.add_get("/api/assistant/library", library)
    app.router.add_post("/api/assistant/models/pull", pull_job_create)
    app.router.add_get("/api/assistant/models/pull", pull_job_list)
    app.router.add_get("/api/assistant/models/pull/{job_id}", pull_job_status)
    app.router.add_post("/api/assistant/models/pull/{job_id}/cancel", pull_job_cancel)
    app.router.add_post("/api/assistant/models/pull-stream", pull)
    app.router.add_delete("/api/assistant/models", remove)
    app.router.add_post("/api/snacks/roundtable-models/{action}", model_snack)
    app.router.add_post("/api/assistant/roundtable", roundtable_job_create)
    app.router.add_get("/api/assistant/roundtable", roundtable_job_list)
    app.router.add_get("/api/assistant/roundtable/{job_id}", roundtable_job_status)
    app.router.add_post("/api/assistant/roundtable/{job_id}/cancel", roundtable_job_cancel)
    app.router.add_post("/api/assistant/roundtable/{job_id}/retry", roundtable_job_retry)
    app.router.add_post("/api/assistant/chat", chat)
