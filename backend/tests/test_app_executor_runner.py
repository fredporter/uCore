"""A02 runner argv tests (S2): pure construction, no daemon required."""

from __future__ import annotations

from pathlib import Path

from app.services.app_catalogue.runner import RunSpec, build_create_argv, host_user


def _spec(**overrides: object) -> RunSpec:
    values: dict = {
        "run_id": "run-1",
        "app_id": "demo-app",
        "image": "example.test/demo@sha256:" + "a" * 64,
        "entrypoint": ["/usr/bin/demo", "--run"],
        "mounts": [
            {"name": "in", "kind": "input", "target": "/data/in", "access": "ro", "host": "/tmp/run/input"},
            {"name": "out", "kind": "output", "target": "/data/out", "access": "rw", "host": "/tmp/run/output"},
        ],
        "network": "none",
        "limits": {"cpus": 1.5, "memory_bytes": 512 * 1024**2, "pids": 64},
    }
    values.update(overrides)
    return RunSpec(**values)


def test_create_argv_is_hardened_and_exact():
    argv = build_create_argv(_spec(env_file=Path("/tmp/run/env.list")))
    joined = " ".join(argv)
    assert argv[:2] == ["docker", "create"]
    assert "--name ucore-apprun-run-1" in joined
    assert "--label ucore.app-run=1" in joined
    assert "--label ucore.app-run.id=run-1" in joined
    assert "--network none" in joined
    assert "--read-only" in joined
    assert "--tmpfs /tmp:size=67108864,mode=1777" in joined
    assert "--cap-drop ALL" in joined
    assert "--security-opt no-new-privileges:true" in joined
    assert "-i=false" in joined
    # Containers run as the host uid so Linux bind mounts stay accessible;
    # an explicit user overrides, "0" keeps the image default.
    assert f"--user {host_user()}" in joined
    assert "--privileged" not in argv
    assert "--cpus 1.5" in joined
    assert f"--memory {512 * 1024**2}" in joined
    assert f"--memory-swap {512 * 1024**2}" in joined
    assert "--pids-limit 64" in joined
    assert "--mount type=bind,source=/tmp/run/input,target=/data/in,readonly" in joined
    assert "--mount type=bind,source=/tmp/run/output,target=/data/out" in joined
    assert ",ro" not in joined and ",rw" not in joined
    assert "--env-file /tmp/run/env.list" in joined
    assert argv[-3:] == ["example.test/demo@sha256:" + "a" * 64, "/usr/bin/demo", "--run"]


def test_loopback_network_uses_host_mode():
    argv = build_create_argv(_spec(network="loopback"))
    index = argv.index("--network")
    assert argv[index + 1] == "host"


def test_no_shell_socket_or_env_flags_ever_appear():
    argv = build_create_argv(_spec(env_file=Path("/tmp/run/env.list")))
    joined = " ".join(argv)
    assert "sh -c" not in joined and "/bin/sh" not in joined
    assert "docker.sock" not in joined and "/var/run" not in joined
    assert "--privileged" not in argv
    assert "-e" not in argv and "--env" not in argv
    assert ":latest" not in joined


def test_integer_cpus_render_without_trailing_zero():
    argv = build_create_argv(_spec(limits={"cpus": 2}))
    assert argv[argv.index("--cpus") + 1] == "2"


def test_explicit_user_overrides_host_default():
    argv = build_create_argv(_spec(user="0"))
    assert argv[argv.index("--user") + 1] == "0"
