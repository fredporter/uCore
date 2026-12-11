#!/usr/local/bin/python3
"""Tiny A02 executor fixture: transform input->output, echo env, sleep, probe.

Modes (argv[1]): ``transform`` (default) copies /data/in/* to /data/out/uppercased
and echoes the DEMO_TOKEN env value to stdout (the executor must scrub it from
captured logs); ``sleep`` sleeps 60s (cancel/timeout proof); ``probe`` tries a
TCP connect to 127.0.0.1:11434 and reports reachability (network=none proof).
"""
import os
import socket
import sys
import time
from pathlib import Path


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "transform"
    if mode == "sleep":
        print("sleeping", flush=True)
        time.sleep(60)
        return 0
    if mode == "probe":
        sock = socket.socket()
        sock.settimeout(2)
        try:
            sock.connect(("127.0.0.1", 11434))
            print("probe: reachable", flush=True)
            return 0
        except OSError as exc:
            print(f"probe: unreachable ({exc.errno})", flush=True)
            return 3
        finally:
            sock.close()
    token = os.environ.get("DEMO_TOKEN", "")
    print(f"token-present:{bool(token)}", flush=True)
    if token:
        print(f"token-value:{token}", flush=True)
    in_dir = Path("/data/in")
    out_dir = Path("/data/out")
    out_dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(in_dir.glob("*")):
        if source.is_file():
            (out_dir / source.name).write_text(source.read_text().upper())
    print("transformed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
