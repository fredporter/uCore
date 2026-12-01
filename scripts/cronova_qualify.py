"""Qualify a pinned Cronova release against its Depot artifact — milestone 1.

Owner: uCore Engineering tooling, run by the Wizard before registering Cronova as a
supervisor. Reproduces the evidence the Cronova plan requires: the pin is verified,
the binary reinstalls offline from Depot, a disposable SQLite fixture starts on
loopback, one YAML dependency succeeds in order, one failed prerequisite blocks its
dependent, and the runtime footprint is recorded.

    python3 scripts/cronova_qualify.py --artifact cronova-v0.5.0-darwin-arm64

Nothing is installed as a service, nothing outside the fixture root is written, and
the fixture is removed unless ``--keep`` is given. Exit status is non-zero when any
assertion fails, so the check can gate a later cutover.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

RECEIPT_SCHEMA = "ucore.cronova.qualification/1"

DEPENDENCY_DAG = """dag_id: qualify_dependency
start_date: "2026-12-01"
catchup: false
max_active_runs: 1
default_retries: 0
tasks:
  - id: prepare
    type: shell
    command: "echo prepare >> {out}/order.log"
  - id: publish
    type: shell
    command: "echo publish >> {out}/order.log"
    deps:
      - prepare
    timeout: 30
"""

BLOCKED_DAG = """dag_id: qualify_blocked
start_date: "2026-12-01"
catchup: false
max_active_runs: 1
tasks:
  - id: broken
    type: shell
    command: "echo failing upstream && exit 3"
    retries: 0
  - id: dependent
    type: shell
    command: "echo SHOULD_NOT_RUN >> {out}/blocked.log"
    deps:
      - broken
    trigger_rule: all_success
"""


class QualifyError(RuntimeError):
    """A milestone-1 assertion failed."""


def depot_root() -> Path:
    override = os.environ.get("SONIC_DEPOT_ROOT", "").strip()
    return Path(override).expanduser() if override else Path("~/Code/Depot").expanduser()


def artifact_entry(root: Path, artifact_id: str) -> dict:
    """Read the Depot manifest entry. The manifest is keyed by artifact id."""
    manifest = root / "depot_manifest.json"
    if not manifest.is_file():
        raise QualifyError(f"no depot manifest at {manifest}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if isinstance(data, dict) and artifact_id in data:
        entry = dict(data[artifact_id])
        entry.setdefault("id", artifact_id)
        return entry
    entries = data.get("artifacts", []) if isinstance(data, dict) else data
    if isinstance(entries, dict):
        entries = entries.values()
    for entry in entries:
        if entry.get("id") == artifact_id:
            return entry
    raise QualifyError(f"artifact {artifact_id!r} is not registered in {root}")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_ready(url: str, timeout: float = 20.0) -> float:
    started = time.time()
    while time.time() - started < timeout:
        try:
            with urllib.request.urlopen(f"{url}/readyz", timeout=1) as response:
                if response.status == 200:
                    return (time.time() - started) * 1000
        except (urllib.error.URLError, OSError):
            time.sleep(0.05)
    raise QualifyError(f"server did not become ready at {url} within {timeout}s")


def cronova(binary: Path, args: list[str], server: str) -> str:
    env = dict(os.environ, CRONOVA_SERVER=server, CRONOVA_OUTPUT="json")
    result = subprocess.run([str(binary), *args], capture_output=True, text=True, env=env, timeout=60, check=False)
    if result.returncode != 0:
        raise QualifyError(f"cronova {' '.join(args)} failed: {result.stderr.strip()[:400]}")
    return result.stdout



def qualify(artifact_id: str, *, keep: bool = False) -> dict:
    root = depot_root()
    entry = artifact_entry(root, artifact_id)
    archive = root / entry["relative_path"]
    if not archive.is_file():
        raise QualifyError(f"archive missing from Depot: {archive}")

    actual = sha256_of(archive)
    if actual != entry["sha256"]:
        raise QualifyError(f"digest mismatch: depot says {entry['sha256']}, file is {actual}")

    fixture = Path(tempfile.mkdtemp(prefix="cronova-qualify-"))
    binary_dir = fixture / "bin"
    binary_dir.mkdir()
    subprocess.run(["tar", "xzf", str(archive), "-C", str(binary_dir)], check=True)
    binary = binary_dir / "cronova"
    if not binary.is_file():
        raise QualifyError("archive did not contain the cronova executable")
    version = subprocess.run([str(binary), "version"], capture_output=True, text=True, timeout=30, check=False)

    dags = fixture / "dags"
    out = fixture / "out"
    dags.mkdir()
    out.mkdir()
    (dags / "qualify_dependency.yaml").write_text(DEPENDENCY_DAG.format(out=out), encoding="utf-8")
    (dags / "qualify_blocked.yaml").write_text(BLOCKED_DAG.format(out=out), encoding="utf-8")

    port = free_port()
    server = f"http://127.0.0.1:{port}"
    log = (fixture / "serve.log").open("w", encoding="utf-8")
    process = subprocess.Popen(
        [str(binary), "serve", "-dags", str(dags), "-db", str(fixture / "data" / "cronova.db"),
         "-logs", str(fixture / "logs"), "-projects", str(fixture / "projects"),
         "-http", f"127.0.0.1:{port}"],
        stdout=log, stderr=subprocess.STDOUT, cwd=str(fixture),
    )
    evidence: dict = {
        "schema": RECEIPT_SCHEMA,
        "at": datetime.now(tz=UTC).isoformat(),
        "version": (version.stdout or "").strip().splitlines()[0] if version.stdout else "",
        "artifact": {key: entry.get(key) for key in
                     ("id", "version", "file_name", "relative_path", "sha256", "size_bytes",
                      "upstream_url", "description")},
        "digest_verified": True,
    }
    try:
        evidence["cold_start_ms"] = round(wait_ready(server))
        cronova(binary, ["trigger", "qualify_dependency"], server)
        cronova(binary, ["trigger", "qualify_blocked"], server)
        evidence.update(collect(binary, server, out, fixture, process))
    finally:
        stop(process, log)

    if not keep:
        shutil.rmtree(fixture, ignore_errors=True)
        evidence["fixture_removed"] = True
    else:
        evidence["fixture_path"] = str(fixture)
        evidence["fixture_removed"] = False
    return evidence



def collect(binary: Path, server: str, out: Path, fixture: Path, process: subprocess.Popen) -> dict:
    """Assert ordering and the blocked dependent, then measure the footprint."""
    deadline = time.time() + 45
    dependency_state = blocked_state = ""
    while time.time() < deadline:
        dependency_state = json.loads(cronova(binary, ["runs", "qualify_dependency"], server))[0]["state"]
        blocked_state = json.loads(cronova(binary, ["runs", "qualify_blocked"], server))[0]["state"]
        if dependency_state in {"success", "failed"} and blocked_state in {"success", "failed"}:
            break
        time.sleep(0.5)

    order = [line.strip() for line in (out / "order.log").read_text(encoding="utf-8").splitlines() if line.strip()]
    run = json.loads(cronova(binary, ["runs", "qualify_blocked"], server))[0]
    detail = json.loads(cronova(binary, ["run", run["run_id"]], server))
    states = {task["task_id"]: task["state"]
              for task in detail.get("tasks", detail.get("task_states", []))}

    if dependency_state != "success":
        raise QualifyError(f"dependency DAG ended {dependency_state!r}")
    if order != ["prepare", "publish"]:
        raise QualifyError(f"dependency order was {order}, expected prepare then publish")
    if blocked_state != "failed":
        raise QualifyError(f"blocked DAG ended {blocked_state!r}, expected failed")
    if (out / "blocked.log").exists():
        raise QualifyError("a dependent task ran despite its prerequisite failing")
    if states.get("dependent") not in {"upstream_failed", "blocked", "none"}:
        raise QualifyError(f"dependent task state was {states.get('dependent')!r}")

    time.sleep(1)
    ps = subprocess.run(["ps", "-o", "rss=", "-p", str(process.pid)], capture_output=True, text=True, check=False)
    return {
        "dependency_order": order,
        "dependency_state": dependency_state,
        "blocked_state": blocked_state,
        "dependent_task_state": states.get("dependent"),
        "idle_rss_bytes": int((ps.stdout or "0").strip() or 0) * 1024,
        "db_bytes": (fixture / "data" / "cronova.db").stat().st_size,
        "log_bytes": sum(path.stat().st_size for path in (fixture / "logs").rglob("*") if path.is_file()),
        "fixture_bytes": sum(path.stat().st_size for path in fixture.rglob("*") if path.is_file()),
        "service_installed": False,
    }


def stop(process: subprocess.Popen, log) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
    log.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", default="cronova-v0.5.0-darwin-arm64", help="Depot artifact id.")
    parser.add_argument("--keep", action="store_true", help="Keep the disposable fixture for inspection.")
    parser.add_argument("--receipt", default="", help="Write the receipt JSON here.")
    args = parser.parse_args()

    try:
        evidence = qualify(args.artifact, keep=args.keep)
    except (QualifyError, subprocess.SubprocessError, KeyError, IndexError, json.JSONDecodeError) as error:
        print(json.dumps({"schema": RECEIPT_SCHEMA, "ok": False, "error": str(error)}, indent=2))
        return 1

    evidence["ok"] = True
    print(json.dumps(evidence, indent=2))
    if args.receipt:
        target = Path(args.receipt).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

