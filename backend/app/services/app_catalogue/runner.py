"""Docker argv builder + runner seam for the isolated app executor (A02/C05 S2).

Pure construction lives here so tests can assert the exact argv without a
daemon: digest-pinned image, argv entrypoint, named staged mounts only,
``--network none``/loopback, hard resource caps, read-only rootfs, all caps
dropped, no new privileges, stdin closed, credentials via a ``0600`` env file
(never ``-e``, which ``docker inspect`` would expose). The executor never
pulls: callers preflight with ``docker image inspect`` and refuse absent
images fail-closed. There is no shell string anywhere in this module.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

CONTAINER_LABEL = "ucore.app-run"
CONTAINER_LABEL_VALUE = "1"


class DockerUnavailable(RuntimeError):
    """The Docker CLI/daemon is absent; runs are refused, core reading is not."""


class DockerImageMissing(RuntimeError):
    """The pinned image is not present locally; the executor never pulls."""


def docker_binary() -> str | None:
    return shutil.which("docker")


@dataclass
class RunSpec:
    """Everything one container start needs, already resolved by the queue."""

    run_id: str
    app_id: str
    image: str
    entrypoint: list[str]
    mounts: list[dict[str, Any]] = field(default_factory=list)  # {name,kind,target,access,host}
    network: str = "none"
    limits: dict[str, Any] = field(default_factory=dict)
    env_file: Path | None = None
    tmpfs_bytes: int = 64 * 1024**2
    # ``uid:gid`` running the container user. Defaults to the host process
    # identity so bind-mounted run dirs (staged inputs, outputs) stay
    # readable/writable on Linux; on macOS/Colima the VM shares the tree and
    # identity-mapped runs behave as before. ``"0"`` = image default user.
    user: str | None = None


def container_name(run_id: str) -> str:
    return f"ucore-apprun-{run_id}"


def host_user() -> str:
    """Host ``uid:gid`` for ``--user`` (see :attr:`RunSpec.user`)."""
    return f"{os.getuid()}:{os.getgid()}"


def scrub_secrets(text: str, secret_values: list[str]) -> str:
    """Remove every resolved credential value from captured log text."""
    cleaned = text
    for value in secret_values:
        if value:
            cleaned = cleaned.replace(value, "[redacted]")
    return cleaned

def _format_cpus(value: Any) -> str:
    number = float(value)
    return str(int(number)) if number == int(number) else str(number)


def build_create_argv(spec: RunSpec, docker: str = "docker") -> list[str]:
    """Build the ``docker create`` argv for one run. Pure; no daemon needed."""
    limits = spec.limits or {}
    argv: list[str] = [
        docker, "create",
        "--name", container_name(spec.run_id),
        "--label", f"{CONTAINER_LABEL}={CONTAINER_LABEL_VALUE}",
        "--label", f"ucore.app-run.id={spec.run_id}",
        "--label", f"ucore.app-run.app={spec.app_id}",
        "--network", "none" if spec.network == "none" else "host",
        "--read-only",
        "--tmpfs", f"/tmp:size={spec.tmpfs_bytes},mode=1777",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true",
        "-i=false",
        "--user", spec.user if spec.user is not None else host_user(),
    ]
    if limits.get("cpus") is not None:
        argv += ["--cpus", _format_cpus(limits["cpus"])]
    if limits.get("memory_bytes") is not None:
        argv += ["--memory", str(int(limits["memory_bytes"]))]
        argv += ["--memory-swap", str(int(limits["memory_bytes"]))]
    if limits.get("pids") is not None:
        argv += ["--pids-limit", str(int(limits["pids"]))]
    for mount in spec.mounts:
        host = str(mount["host"])
        target = str(mount["target"])
        access = str(mount["access"])
        # Docker's --mount grammar: read-only mounts carry ``readonly``; a
        # bare ``ro`` is rejected as an invalid field (live-proven in S7).
        suffix = ",readonly" if access == "ro" else ""
        argv += ["--mount", f"type=bind,source={host},target={target}{suffix}"]
    if spec.env_file is not None:
        argv += ["--env-file", str(spec.env_file)]
    argv.append(spec.image)
    argv += list(spec.entrypoint)
    return argv


def build_start_argv(container_id: str, docker: str = "docker") -> list[str]:
    return [docker, "start", container_id]


def build_logs_argv(container_id: str, docker: str = "docker") -> list[str]:
    return [docker, "logs", "--follow", container_id]


def build_wait_argv(container_id: str, docker: str = "docker") -> list[str]:
    return [docker, "wait", container_id]


def build_kill_argv(container_id: str, docker: str = "docker") -> list[str]:
    return [docker, "kill", "--signal", "TERM", container_id]


def build_kill9_argv(container_id: str, docker: str = "docker") -> list[str]:
    return [docker, "kill", "--signal", "KILL", container_id]


def build_rm_argv(container_id: str, docker: str = "docker") -> list[str]:
    return [docker, "rm", "-f", container_id]


def build_image_inspect_argv(image: str, docker: str = "docker") -> list[str]:
    return [docker, "image", "inspect", image]


def build_ps_argv(docker: str = "docker") -> list[str]:
    return [
        docker, "ps", "-a", "--filter", f"label={CONTAINER_LABEL}={CONTAINER_LABEL_VALUE}",
        "--format", "{{.ID}} {{.Names}}",
    ]


class DockerRunner(Protocol):
    """The seam the queue drives; tests inject a fake, production uses subprocess."""

    async def daemon_ok(self) -> bool: ...
    async def image_present(self, image: str) -> bool: ...
    async def create(self, spec: RunSpec) -> str: ...
    async def start(self, container_id: str) -> None: ...
    async def logs(self, container_id: str): ...  # async iterator of str chunks
    async def wait(self, container_id: str) -> int: ...
    async def kill(self, container_id: str, *, force: bool = False) -> None: ...
    async def remove(self, container_id: str) -> None: ...
    async def list_run_containers(self) -> list[tuple[str, str]]: ...


class SubprocessDockerRunner:
    """Real Docker CLI runner. Every call is an argv list; never a shell."""

    def __init__(self, docker: str | None = None) -> None:
        self._docker = docker or docker_binary() or "docker"

    async def _run_capture(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        return await asyncio.to_thread(
            subprocess.run, argv, capture_output=True, text=True, timeout=60, check=False,
        )

    async def daemon_ok(self) -> bool:
        try:
            result = await self._run_capture([self._docker, "info"])
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    async def image_present(self, image: str) -> bool:
        try:
            result = await self._run_capture(build_image_inspect_argv(image, self._docker))
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    async def create(self, spec: RunSpec) -> str:
        result = await self._run_capture(build_create_argv(spec, self._docker))
        if result.returncode != 0:
            raise DockerUnavailable((result.stderr or result.stdout or "docker create failed").strip())
        return result.stdout.strip().splitlines()[-1].strip()

    async def start(self, container_id: str) -> None:
        result = await self._run_capture(build_start_argv(container_id, self._docker))
        if result.returncode != 0:
            raise DockerUnavailable((result.stderr or "docker start failed").strip())

    async def logs(self, container_id: str):
        process = await asyncio.create_subprocess_exec(
            *build_logs_argv(container_id, self._docker),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
        )
        try:
            while True:
                chunk = await process.stdout.read(4096)  # type: ignore[union-attr]
                if not chunk:
                    break
                yield chunk.decode("utf-8", errors="replace")
        finally:
            with __import__("contextlib").suppress(Exception):
                process.kill()
            with __import__("contextlib").suppress(Exception):
                await process.wait()

    async def wait(self, container_id: str) -> int:
        result = await asyncio.to_thread(
            subprocess.run, build_wait_argv(container_id, self._docker),
            capture_output=True, text=True, timeout=3700, check=False,
        )
        text = (result.stdout or "").strip()
        try:
            return int(text.splitlines()[-1].strip()) if text else result.returncode
        except (ValueError, IndexError):
            return result.returncode

    async def kill(self, container_id: str, *, force: bool = False) -> None:
        argv = build_kill9_argv(container_id, self._docker) if force else build_kill_argv(container_id, self._docker)
        with __import__("contextlib").suppress(Exception):
            await self._run_capture(argv)

    async def remove(self, container_id: str) -> None:
        with __import__("contextlib").suppress(Exception):
            await self._run_capture(build_rm_argv(container_id, self._docker))

    async def list_run_containers(self) -> list[tuple[str, str]]:
        result = await self._run_capture(build_ps_argv(self._docker))
        rows: list[tuple[str, str]] = []
        if result.returncode != 0:
            return rows
        for line in (result.stdout or "").splitlines():
            parts = line.strip().split(maxsplit=1)
            if len(parts) == 2:
                rows.append((parts[0], parts[1]))
        return rows
