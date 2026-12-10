"""Research API — BrowserUI research queue endpoints.

POST /api/research/start   — enqueue a scrape+summarise+save job
GET  /api/research/status  — poll job progress
GET  /api/research/list    — list all jobs
POST /api/research/process — process next pending job
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from html import unescape
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

from aiohttp import web

from app.core.canon_guard import CanonWriteDenied
from app.core.settings import settings

from ..services.research_queue import VAULT_LAYERS, ResearchQueue

log = logging.getLogger("ucore.research_api")
_queue: ResearchQueue | None = None


async def research_queue_ctx(app):
    """Own one durable research worker for the uCore service lifecycle."""
    global _queue
    queue = get_queue()
    await queue.start()
    try:
        yield
    finally:
        await queue.stop()
        _queue = None


def get_queue() -> ResearchQueue:
    global _queue
    if _queue is None:
        _queue = ResearchQueue()
    return _queue


async def handle_research_start(request: web.Request) -> web.Response:
    """POST /api/research/start — enqueue a new research job."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    url = body.get("url", "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return web.json_response({"error": "Valid URL required"}, status=400)

    binder = (body.get("binder") or "").strip() or None
    tags = body.get("tags", [])
    mode = body.get("mode", "summarise")

    vault_layer = str(body.get("vault_layer") or "user").strip().lower()
    if vault_layer == "public":
        return web.json_response(
            {"error": "vault_layer 'public' is read-only (Layer 0 canon)"}, status=403
        )
    if vault_layer not in VAULT_LAYERS:
        return web.json_response(
            {"error": f"Unknown vault_layer: {vault_layer}", "valid_layers": list(VAULT_LAYERS)},
            status=400,
        )

    mission_id = body.get("mission_id")
    if mission_id is not None:
        if not isinstance(mission_id, str) or not mission_id.strip():
            return web.json_response({"error": "Invalid mission ID"}, status=400)
        mission_id = mission_id.strip()
        try:
            uuid.UUID(mission_id)
        except ValueError:
            return web.json_response({"error": "Invalid mission ID"}, status=400)

    q = get_queue()
    try:
        job_id = await q.enqueue(
            url=url, binder=binder, tags=tags, mode=mode,
            mission_id=mission_id, vault_layer=vault_layer,
        )
    except CanonWriteDenied as exc:
        return web.json_response({"error": str(exc)}, status=403)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    return web.json_response(
        {
            "job_id": job_id, "state": "pending", "binder": binder or "",
            "mission_id": mission_id, "vault_layer": vault_layer,
        }
    )


async def handle_research_search(request: web.Request) -> web.Response:
    """Search public sources for URLs that can enter the local research queue."""
    query = request.query.get("q", "").strip()
    if not query:
        return web.json_response({"results": [], "count": 0})
    try:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=12)
        headers = {"User-Agent": "Mozilla/5.0 (compatible; uCore-Research/1.0)"}
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(url) as response:
                if not response.ok:
                    raise RuntimeError(f"Search HTTP {response.status}")
                html = await response.text(errors="replace")
        results = []
        pattern = re.compile(
            r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        for href, title_html in pattern.findall(html):
            target = unescape(href)
            parsed = urlparse(target)
            if parsed.netloc.endswith("duckduckgo.com"):
                target = unquote(parse_qs(parsed.query).get("uddg", [target])[0])
            title = unescape(re.sub(r"<[^>]+>", "", title_html)).strip()
            if target.startswith(("http://", "https://")) and title:
                results.append(
                    {"title": title, "url": target, "description": f"Web result for {query}"}
                )
            if len(results) >= 10:
                break
        return web.json_response({"results": results, "count": len(results), "query": query})
    except Exception as exc:
        log.warning("Web research search failed: %s", exc)
        return web.json_response(
            {"results": [], "count": 0, "query": query, "error": str(exc)}, status=502
        )


async def handle_research_status(request: web.Request) -> web.Response:
    """GET /api/research/status?job_id=... — poll job status."""
    job_id = request.query.get("job_id", "").strip()
    if not job_id:
        return web.json_response({"error": "job_id query param required"}, status=400)
    q = get_queue()
    status = await q.status(job_id)
    if status is None:
        return web.json_response({"error": "Job not found"}, status=404)
    return web.json_response(status)


async def handle_research_list(request: web.Request) -> web.Response:
    """GET /api/research/list?state=...&binder=...&mission_id=... — list jobs."""
    state = request.query.get("state")
    binder = request.query.get("binder")
    mission_id = request.query.get("mission_id")
    q = get_queue()
    jobs = await q.list_jobs(state=state, binder=binder, mission_id=mission_id)
    return web.json_response({"jobs": jobs, "count": len(jobs), "worker": q.summary()})


async def handle_research_cancel(request):
    try:
        result = await get_queue().cancel(request.match_info["job_id"])
        return web.json_response(result)
    except KeyError:
        return web.json_response({"error": "Job not found"}, status=404)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=409)


async def handle_research_retry(request):
    try:
        result = await get_queue().retry(request.match_info["job_id"])
        return web.json_response(result)
    except KeyError:
        return web.json_response({"error": "Job not found"}, status=404)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=409)


async def handle_research_process(request: web.Request) -> web.Response:
    """POST /api/research/process — process next pending job."""
    q = get_queue()
    result = await q.process_next()
    if result is None:
        return web.json_response({"processed": False, "message": "No pending jobs"})
    return web.json_response({"processed": True, "job": result})


async def handle_research_enhance(request: web.Request) -> web.Response:
    """POST /api/research/enhance — enhance existing content via ChatUI.

    Body: { title: "...", content: "...", binder: "..." }
    Returns: { enhanced: "...", suggested_tags: [...] }
    """
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON"}, status=400)
    title = body.get("title", "").strip()
    content = body.get("content", "").strip()
    if not content:
        return web.json_response({"error": "content required"}, status=400)
    try:
        from .chat import get_router

        router = get_router()
        prompt = (
            f"Expand and enhance the following document with deeper analysis, "
            f"additional context, and relevant citations. "
            f"Add 3-5 suggested tags with # prefix. Use markdown.\n\n"
            f"Title: {title}\n\n{content[:3000]}"
        )
        sr = await router.chat(
            messages=[{"role": "user", "content": prompt}],
            model="ollama/qwen2.5-coder:3b",
            temperature=0.3,
        )
        enhanced = sr.get("content", content)
        # Extract hashtags
        import re

        tags = re.findall(r"#\w+", enhanced)
        return web.json_response(
            {
                "enhanced": enhanced,
                "original": content,
                "suggested_tags": list(set(tags))[:10],
            }
        )
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_research_stream(request: web.Request) -> web.StreamResponse:
    """GET /api/research/stream/{job_id} — SSE streaming for job progress."""
    job_id = request.match_info.get("job_id", "").strip()
    if not job_id:
        return web.json_response({"error": "job_id required"}, status=400)
    q = get_queue()
    resp = web.StreamResponse(
        status=200,
        reason="OK",
        headers={
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
    await resp.prepare(request)
    import json

    last_state = None
    for _ in range(60):  # max 60 seconds
        status = await q.status(job_id)
        if status is None:
            await resp.write(b'data: {"error":"not found"}\n\n')
            break
        if status["state"] != last_state:
            await resp.write(f"data: {json.dumps(status)}\n\n".encode())
            last_state = status["state"]
        if status["state"] in ("completed", "failed", "cancelled"):
            break
        await asyncio.sleep(1)
    return resp


async def handle_binder_search(request: web.Request) -> web.Response:
    """GET /api/binder/search?q=... — cross-binder full-text search."""
    query = request.query.get("q", "").strip().lower()
    if not query:
        return web.json_response({"results": [], "count": 0})
    vault = settings.vault_root
    results = []
    if vault.exists():
        for md in vault.rglob("*.md"):
            try:
                text = md.read_text(encoding="utf-8", errors="ignore").lower()
                if query in text:
                    rel = str(md.relative_to(vault))
                    binder = rel.split("/")[0] if "/" in rel else "root"
                    results.append(
                        {
                            "path": str(vault / rel),
                            "binder": binder,
                            "title": md.stem.replace("-", " ").title(),
                            "snippet": text[
                                max(0, text.find(query) - 40) : text.find(query) + len(query) + 80
                            ],
                        }
                    )
            except Exception:
                continue
    results = results[:20]
    return web.json_response({"results": results, "count": len(results)})


async def handle_vault_scan(request: web.Request) -> web.Response:
    """GET /api/research/vault-scan — scan binders for gaps and freshness."""
    import json
    from datetime import UTC, datetime, timedelta
    vault = settings.vault_root
    gaps = []
    now = datetime.now(UTC)
    if vault.exists():
        for d in sorted(vault.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            bj = d / "binder.json"
            if not bj.is_file():
                continue
            meta = {}
            if bj.exists():
                try:
                    meta = json.loads(bj.read_text())
                except Exception:
                    pass
            score = meta.get("score", 0)
            sources = meta.get("sources", [])
            updated = meta.get("updated", "")
            # Low quality
            if score < 2:
                gaps.append(
                    {
                        "topic": d.name,
                        "reason": f"Low quality score ({score}/5) — needs research",
                        "priority": "high" if score == 0 else "medium",
                    }
                )
            # No sources
            elif not sources:
                gaps.append(
                    {
                        "topic": d.name,
                        "reason": "No sources — needs initial research",
                        "priority": "high",
                    }
                )
            # Stale (older than 30 days)
            elif updated:
                try:
                    dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
                    age = (now - dt).days
                    if age > 30:
                        gaps.append(
                            {
                                "topic": d.name,
                                "reason": f"Stale ({age} days old) — consider re-research",
                                "priority": "low",
                            }
                        )
                except Exception:
                    pass
    gaps.sort(key=lambda g: {"high": 0, "medium": 1, "low": 2}[g["priority"]])
    return web.json_response({"gaps": gaps, "count": len(gaps)})
