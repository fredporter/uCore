"""uCore — unified backend entry point

Usage:
    python -m backend.app                     Start with default settings
    python -m backend.app --port 8484
    python -m backend.app --port 8484 --auto-start
    python -m backend.app --help
    UCORE_DEBUG=1 python -m backend.app
"""
from __future__ import annotations

import argparse
import os
import socket
import time
import urllib.request

from .core.logging import log
from .core.settings import settings


def _port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex((host, port)) == 0


def _health_is_ready(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}/health",
            timeout=1.0,
        ) as response:
            return response.status == 200
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="uCore — unified daemon")
    parser.add_argument(
        "--port", type=int, default=settings.port,
        help="Port to listen on (default: %(default)s)",
    )
    parser.add_argument(
        "--host", type=str, default=settings.host,
        help="Host to bind to (default: %(default)s)",
    )
    parser.add_argument(
        "--auto-start", action="store_true", default=settings.auto_start,
        help="Auto-start surfaces on boot",
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="Enable debug logging (or set UCORE_DEBUG=1)",
    )
    args = parser.parse_args()

    # Override settings from CLI args
    settings.port = args.port
    settings.host = args.host
    settings.auto_start = args.auto_start
    if args.debug:
        settings.debug = True

    # The console has no authentication story of its own, so binding beyond loopback
    # is a decision, not a default. UCORE_ALLOW_REMOTE=1 is that decision.
    from app.services.installation import ALLOW_REMOTE_ENV, BindingError, enforce_loopback

    try:
        enforce_loopback(settings.host)
    except BindingError as exc:
        log.error("%s", exc)
        raise SystemExit(2) from exc
    if settings.host.strip().casefold() not in {"127.0.0.1", "::1", "localhost"}:
        log.warning(
            "Binding %s: the console is reachable beyond this machine because %s is set",
            settings.host,
            ALLOW_REMOTE_ENV,
        )

    log.info("╔══════════════════════════════════════════╗")
    log.info("║       uCore v%s — unified daemon        ║", settings.version)
    log.info("╚══════════════════════════════════════════╝")
    log.info("Host: %s:%d", settings.host, settings.port)
    log.info("Debug: %s", settings.debug)
    log.info("Auto-start surfaces: %s", settings.auto_start)

    # ── Startup Health Check ──────────────────────────────────
    log.info("Running startup health checks...")
    try:
        import asyncio

        from .services.system_health import get_full_health, run_self_repair
        health = asyncio.run(get_full_health())
        status = health.get("status", "unknown")
        passed = health.get("passed_checks", 0)
        total = health.get("total_checks", 0)
        if status == "healthy":
            log.info("✅ Startup health: %s (%d/%d checks passed)",
                     status, passed, total)
        elif status == "degraded":
            log.warning("⚠️  Startup health: DEGRADED (%d/%d checks passed)",
                        passed, total)
            for c in health.get("components", []):
                if not c.get("ok"):
                    log.warning("   ✗ %s: %s", c["name"], c["message"])
            log.info("   Attempting self-repair...")
            repair = asyncio.run(run_self_repair())
            log.info("   Repair: %d successful, %d failed → health after: %s",
                     repair.get("repairs_successful", 0),
                     repair.get("repairs_failed", 0),
                     repair.get("health_after_repair", "unknown"))
        else:
            log.error("❌ Startup health: UNHEALTHY (%d/%d checks passed)",
                      passed, total)
            for c in health.get("components", []):
                if not c.get("ok"):
                    log.error("   ✗ %s: %s", c["name"], c["message"])
            log.error("   Server will start but may be unstable.")
    except Exception as exc:
        log.warning("⚠️  Startup health check error: %s", exc)

    # Delegate to snackbar
    from .core.snackbar import main as run_snackbar
    run_snackbar()


if __name__ == "__main__":
    main()
