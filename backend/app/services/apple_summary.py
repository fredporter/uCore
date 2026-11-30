"""Invoke the optional uCoreMac helper for on-device Apple Intelligence."""

import asyncio
import os
import sys
from pathlib import Path


async def summarise_excerpt(excerpt: str) -> dict:
    configured = os.environ.get("UCORE_APPLE_SUMMARY_HELPER")
    helper = Path(configured) if configured else None
    if sys.platform != "darwin" or not helper or not helper.is_absolute() or not helper.is_file():
        raise ValueError("The macOS on-device summary helper is unavailable.")

    process = await asyncio.create_subprocess_exec(
        str(helper),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(45):
            output, _ = await process.communicate(excerpt.encode("utf-8"))
    except TimeoutError as exc:
        raise ValueError("The Apple on-device summary timed out.") from exc
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    content = output.decode("utf-8").strip()
    if process.returncode or not content:
        raise ValueError("The Apple on-device model could not generate a summary.")
    return {"content": content, "model": "apple-system-on-device"}
