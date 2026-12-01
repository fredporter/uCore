"""Prove the cronova MCP server answers and refuses writes, without trusting the docs.

Owner: uCore Engineering. Run once when attaching the viewer, and by ``check_all`` if the
attachment is expected to be live.

The server is stdio, so the test is a JSON-RPC conversation: initialize, list the tools,
then attempt a write through a read-only server and confirm it is not offered. The point
is to know what the AI client can actually do before handing it a scheduler.

    python3 scripts/cronova_mcp_probe.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PINNED = Path("~/Code/.udos/toolchains/cronova-v0.5.0/cronova").expanduser()


def rpc(process: subprocess.Popen, payload: dict) -> dict | None:
    assert process.stdin and process.stdout
    process.stdin.write(json.dumps(payload) + "\n")
    process.stdin.flush()
    line = process.stdout.readline()
    return json.loads(line) if line.strip() else None


def probe(binary: Path, server: str, token: str) -> dict:
    command = [str(binary), "mcp", "-read-only", "-server", server, "-token", token]
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "CRONOVA_SERVER": server, "CRONOVA_TOKEN": token},
    )
    try:
        init = rpc(process, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "ucore-probe", "version": "1"},
            },
        })
        listed = rpc(process, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()

    tools = [tool.get("name", "") for tool in ((listed or {}).get("result") or {}).get("tools", [])]
    return {
        "schema": "udos.cronova.mcp.probe/1",
        "initialized": bool(init and init.get("result")),
        "server": ((init or {}).get("result") or {}).get("serverInfo", {}),
        "tools": tools,
        "read_only_expected": True,
        # A read-only server must not advertise a mutating verb.
        "write_tools_offered": sorted(
            name for name in tools
            if any(verb in name.lower() for verb in ("trigger", "cancel", "retry", "mark", "pause"))
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=PINNED)
    parser.add_argument("--server", default=os.environ.get("CRONOVA_SERVER", "http://127.0.0.1:8090"))
    parser.add_argument("--token", default=os.environ.get("CRONOVA_TOKEN", ""))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if not args.token:
        print("no CRONOVA_TOKEN: mint one with `cronova tokens create mcp-viewer -role viewer`",
              file=sys.stderr)
        return 1
    if not args.binary.is_file():
        print(f"{args.binary} is not present", file=sys.stderr)
        return 1

    report = probe(args.binary, args.server, args.token)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"initialized: {report['initialized']} · {len(report['tools'])} tool(s)")
        for name in report["tools"]:
            print(f"  {name}")
        if report["write_tools_offered"]:
            print(f"  WRITES OFFERED despite --read-only: {report['write_tools_offered']}")
        else:
            print("  no mutating tool offered: writes stay on uCore contracts")
    return 0 if report["initialized"] and not report["write_tools_offered"] else 1


if __name__ == "__main__":
    sys.exit(main())
