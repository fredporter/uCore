"""Repair the configured User Vault seed or swap a Vault with a reversible receipt."""

import argparse
import fcntl
import json
import os
import re
from pathlib import Path
from uuid import uuid4

from app.api.user_workflow import _seed_plain_user_vault
from app.core.settings import settings


def recovery_paths() -> tuple[Path, Path]:
    vault = settings.vault_root.expanduser().absolute()
    if vault.is_symlink():
        raise ValueError("The configured User Vault is a symbolic link.")
    vault = vault.resolve()
    runtime = settings.udos_home.resolve()
    other_roots = (
        settings.shared_vault_root.resolve(),
        settings.public_vault_root.resolve(),
        Path(__file__).resolve().parents[2],
    )
    if any(vault.is_relative_to(root) or root.is_relative_to(vault) for root in other_roots):
        raise ValueError("The configured User Vault overlaps another protected root.")
    if vault.is_relative_to(runtime) or runtime.is_relative_to(vault) or Path.home().resolve().is_relative_to(vault):
        raise ValueError("The configured User Vault overlaps the runtime or home root.")
    quarantine = runtime / "quarantine" / "user-vault"
    if quarantine.resolve() != quarantine:
        raise ValueError("The User Vault recovery directory contains a symbolic link.")
    return vault, quarantine


def destroy(vault: Path, receipt: Path) -> dict:
    if not vault.is_dir():
        raise ValueError("The configured User Vault must exist.")
    if vault.stat().st_dev != receipt.parent.stat().st_dev:
        raise ValueError("Vault and quarantine must share a filesystem for a reversible swap.")
    receipt.mkdir(mode=0o700)
    original = receipt / "original"
    seed = receipt / "seed"
    _seed_plain_user_vault(seed)
    (receipt / "receipt.json").write_text(
        json.dumps({"vault": str(vault), "id": receipt.name}) + "\n", encoding="utf-8"
    )
    vault.rename(original)
    try:
        seed.rename(vault)
    except OSError:
        if not os.path.lexists(vault):
            original.rename(vault)
        raise
    return {"receipt": receipt.name, "original": str(original), "vault": str(vault)}


def restore(vault: Path, receipt: Path) -> dict:
    if receipt.is_symlink():
        raise ValueError("The recovery receipt directory is a symbolic link.")
    original = receipt / "original"
    replacement = receipt / "replacement"
    record = json.loads((receipt / "receipt.json").read_text(encoding="utf-8"))
    if record != {"vault": str(vault), "id": receipt.name}:
        raise ValueError("The receipt belongs to a different Vault.")
    if original.is_symlink() or not original.is_dir():
        raise ValueError("The receipt has no original Vault to restore.")
    if os.path.lexists(vault):
        if not vault.is_dir() or os.path.lexists(replacement):
            raise ValueError("The existing Vault or replacement needs manual review.")
        vault.rename(replacement)
    try:
        original.rename(vault)
    except OSError:
        if replacement.is_dir() and not os.path.lexists(vault):
            replacement.rename(vault)
        raise
    return {"receipt": receipt.name, "vault": str(vault), "replacement": str(replacement)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["destroy", "restore", "undo", "repair"])
    parser.add_argument("--receipt")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    restoring = args.operation in {"restore", "undo"}
    if restoring and not re.fullmatch(r"[0-9a-f]{32}", args.receipt or ""):
        parser.error("restore or undo requires a valid --receipt ID")
    if not restoring and args.receipt:
        parser.error("--receipt is only used for restore or undo")
    receipt_id = args.receipt or uuid4().hex
    try:
        vault, quarantine = recovery_paths()
        if not args.apply:
            result = {"operation": args.operation, "vault": str(vault), "apply": False}
            if restoring:
                result["receipt"] = receipt_id
        else:
            quarantine.mkdir(parents=True, exist_ok=True, mode=0o700)
            with (quarantine / "recovery.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                vault, quarantine = recovery_paths()
                if args.operation == "repair":
                    result = _seed_plain_user_vault(vault)
                elif restoring:
                    result = restore(vault, quarantine / receipt_id)
                else:
                    result = destroy(vault, quarantine / receipt_id)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\nCheck the runtime quarantine for recovery receipts.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
