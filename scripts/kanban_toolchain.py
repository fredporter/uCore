"""Install and resolve the reviewed Engineering Kanban toolchain."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "config" / "kanban-toolchain"
SELECTION = "UCORE_KANBAN_TOOLCHAIN"
ENTRIES = {"kanban": "dist/cli.js", "cline": "bin/cline"}
PINS = {
    "kanban": ("0.1.70", "39084bbfd9a28d899fa63c914b9f6d8744cef1a9a6562a9964b6a36dcb63b429"),
    "cline": ("3.0.76", "34aa3b458039adbcebc9c0f486483df99d39d6b4723a9559ef02ea5c4c6612db"),
}



PAUSED_MESSAGE = "Legacy Kanban is paused. The board export is available in kanban.json."


def kanban_paused(udos_home: Path | None = None) -> bool:
    if udos_home is None:
        workspace = Path(__file__).resolve().parents[2]
        udos_home = Path(os.environ.get("UDOS_HOME") or workspace / ".udos").expanduser()
    return (udos_home / "runtime" / "kanban-paused").exists()

def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package_version(root: Path, name: str) -> str:
    return json.loads((root / "node_modules" / name / "package.json").read_text())["version"]


def managed_command(root: Path, name: str) -> list[str]:
    """Select a verified entry point and invoke it with the recorded Node binary."""
    try:
        receipt = json.loads((root / "install.json").read_text())
        node = Path(receipt["node"])
        package = (root / "node_modules" / name).resolve(strict=True)
        entry = (package / ENTRIES[name]).resolve(strict=True)
        version, artifact = PINS[name]
        installed = receipt["packages"][name]
        if (
            receipt["schema"] != "ucore.kanban-toolchain/1"
            or not node.is_absolute()
            or not os.access(node, os.X_OK)
            or not package.is_relative_to(root / "node_modules")
            or not entry.is_relative_to(package)
            or (installed["version"], installed["artifact_sha256"]) != (version, artifact)
            or digest(root / "package-lock.json") != receipt["lock_sha256"]
            or package_version(root, name) != version
            or digest(entry) != installed["entry_sha256"]
        ):
            raise ValueError("installed entry, version or artifact digest differs from the receipt")
        command = [str(node), str(entry)]
        if name == "cline":
            native_root = root / "node_modules" / "@cline"
            native = (root / installed["native_path"]).resolve(strict=True)
            if (
                not native.is_relative_to(native_root)
                or not os.access(native, os.X_OK)
                or digest(native) != installed["native_sha256"]
            ):
                raise ValueError("native Cline binary differs from the receipt")
            command = ["/usr/bin/env", f"CLINE_BIN_PATH={native}", *command]
        return command
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f"Invalid managed {name} at {root}: {exc}") from exc


def tool_command(name: str) -> list[str]:
    """Use the reviewed selection when configured, or resolve an existing installation."""
    selected = os.environ.get(SELECTION)
    if selected:
        root = Path(selected).expanduser()
        if not root.is_absolute():
            raise RuntimeError(f"{SELECTION} must be an absolute path.")
        return managed_command(root.resolve(), name)

    nvm = Path(os.environ.get("NVM_DIR", Path.home() / ".nvm"))
    candidates = sorted((nvm / "versions" / "node").glob(f"*/bin/{name}"), reverse=True)
    on_path = shutil.which(name)
    if on_path:
        candidates.insert(0, Path(on_path))
    candidates.extend(Path(prefix) / name for prefix in ("/opt/homebrew/bin", "/usr/local/bin"))
    for candidate in candidates:
        if not os.access(candidate, os.X_OK):
            continue
        entry = candidate.resolve()
        if name == "kanban" and entry.suffix != ".js":
            return [str(candidate)]
        node = candidate.parent / "node"
        if not os.access(node, os.X_OK):
            node_on_path = shutil.which("node")
            if node_on_path is None:
                continue
            node = Path(node_on_path)
        if name == "kanban":
            return [str(node), str(entry)]
        # Ignore CLI shims that do not resolve to the compatible npm package.
        try:
            manifest = json.loads((entry.parent.parent / "package.json").read_text())
        except (OSError, ValueError):
            continue
        if manifest.get("name") == name and manifest.get("version") == PINS[name][0]:
            return [str(node), str(entry)]
    raise RuntimeError(f"No compatible {name} installation found. Set {SELECTION} after verifying a managed install.")


def install(depot: Path, cache: Path, destination: Path) -> None:
    """Populate a new prefix from verified Depot tarballs and a seeded npm cache."""
    packages = {}
    for name, (version, expected) in PINS.items():
        tarball = depot / f"{name}-{version}.tgz"
        if digest(tarball) != expected:
            raise ValueError(f"SHA-256 mismatch for {tarball}")
        packages[name] = {"version": version, "artifact_sha256": expected}
    node = shutil.which("node")
    npm = shutil.which("npm")
    if not node or not npm:
        raise RuntimeError("Node.js 22+ and npm are required.")
    node = str(Path(node).resolve())
    node_version = subprocess.check_output([node, "--version"], text=True, timeout=30).strip()
    if int(node_version.removeprefix("v").split(".")[0]) < 22:
        raise RuntimeError(f"Node.js 22+ is required, found {node_version}.")
    destination.mkdir(parents=True)
    for filename in ("package.json", "package-lock.json"):
        shutil.copyfile(CONFIG / filename, destination / filename)
    args = [node, str(Path(npm).resolve()), "--cache", str(cache), "--offline"]
    for name, (version, _) in PINS.items():
        subprocess.run(args + ["cache", "add", str(depot / f"{name}-{version}.tgz")],
                       cwd=destination, check=True)
    subprocess.run(args + ["ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=destination, check=True)
    for name, installed in packages.items():
        if package_version(destination, name) != installed["version"]:
            raise ValueError(f"Unexpected package version for {name}.")
        entry = destination / "node_modules" / name / ENTRIES[name]
        installed["entry_sha256"] = digest(entry)
        command = [node, str(entry)]
        if name == "cline":
            platform = subprocess.check_output(
                [node, "-p", 'process.platform + "-" + process.arch'], text=True
            ).strip()
            native = Path("node_modules") / "@cline" / f"cli-{platform}" / "bin" / "cline"
            installed["native_path"] = str(native)
            installed["native_sha256"] = digest(destination / native)
            command = ["/usr/bin/env", f"CLINE_BIN_PATH={destination / native}", *command]
        actual = subprocess.check_output(command + ["--version"], text=True, timeout=30).strip()
        if actual != installed["version"]:
            raise ValueError(f"Expected {name} {installed['version']}, got {actual}.")
    receipt = {
        "schema": "ucore.kanban-toolchain/1",
        "node": node,
        "node_version": node_version,
        "lock_sha256": digest(destination / "package-lock.json"),
        "packages": packages,
    }
    pending = destination / "install.tmp"
    pending.write_text(json.dumps(receipt, indent=2) + "\n")
    pending.replace(destination / "install.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=PINS)
    parser.add_argument("--depot", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    inputs = (args.depot, args.cache, args.destination)
    if args.check and any(inputs):
        parser.error("--check cannot be combined with install paths")
    if not args.check and not all(inputs):
        parser.error("--depot, --cache and --destination are required for installation")
    try:
        if args.check:
            command = tool_command(args.check)
            print(subprocess.check_output(command + ["--version"], text=True, timeout=30).strip())
        else:
            install(args.depot.resolve(), args.cache.resolve(), args.destination.resolve())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
