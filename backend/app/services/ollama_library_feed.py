"""Import the official Ollama catalogue into the local Feed Pod."""
import re
from html.parser import HTMLParser

import httpx

SOURCE = "ollama-library"
URL = "https://ollama.com/library"


class _LibraryLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names: dict[str, None] = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        match = re.fullmatch(r"/library/([a-z0-9][a-z0-9._-]{0,79})", href)
        if match:
            self.names[match[1]] = None


async def sync_library(feed, *, limit=50):
    parser = _LibraryLinks()
    async with httpx.AsyncClient(timeout=12) as client:
        async with client.stream("GET", URL) as response:
            response.raise_for_status()
            if response.url != httpx.URL(URL):
                raise ValueError("Unexpected Ollama library URL")
            size = 0
            async for chunk in response.aiter_text():
                size += len(chunk)
                if size > 2_000_000:
                    raise ValueError("Ollama library exceeds the import size limit")
                parser.feed(chunk)
    parser.close()
    if not parser.names:
        raise ValueError("No model links found in the Ollama library")
    names = list(parser.names)[:limit]
    for name in names:
        await feed.ingest_activity(
            source=SOURCE, type="model_listing", external_id=name,
            title=name, url=f"{URL}/{name}", content="Official Ollama model listing",
        )
    return {"ok": True, "source": SOURCE, "imported": len(names)}
