"""Pin API keys from the environment into the encrypted secret store.

Owner: uCore Engineering. Run once per key, by the Wizard.

The store already *appears* to hold the keys, because ``SecretStore.sync_from_env`` copies
any matching environment variable in at load time. That is a mirror, not a home: remove the
variable and the key is gone. Pinning writes the value into the store as the record, and
then says whether an environment copy still exists so it can be retired deliberately.

Values are never printed. Only names, lengths and masked prefixes.

    python3 scripts/secret_pin.py OPENROUTER_API_KEY
    python3 scripts/secret_pin.py --from-env-all
    python3 scripts/secret_pin.py OPENROUTER_API_KEY --check
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

#: Keys the ecosystem expects to find in the store, and whether the absence is a problem.
#: Ollama needs no key; listing it as optional stops the check from crying wolf.
EXPECTED = (
    ("OPENROUTER_API_KEY", True),
    ("GITHUB_TOKEN", True),
    ("OLLAMA_API_KEY", False),
)


def mask(value: str) -> str:
    if not value:
        return "(empty)"
    return f"{value[:4]}…{value[-2:]} ({len(value)} chars)" if len(value) > 8 else "(short)"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="Secret names to pin.")
    parser.add_argument("--from-env-all", action="store_true",
                        help="Pin every expected key that is present in the environment.")
    parser.add_argument("--check", action="store_true",
                        help="Report where each expected key lives, without writing.")
    args = parser.parse_args()

    from app.secret.store import get_store

    store = get_store()
    present = {item["name"] for item in store.list()}

    if args.check or (not args.names and not args.from_env_all):
        for name, required in EXPECTED:
            stored = name in present
            in_env = bool(os.environ.get(name))
            location = " + ".join(
                part for part, yes in (("store", stored), ("env", in_env)) if yes
            )
            if not location:
                location = "MISSING" if required else "not needed"
            print(f"{name:24s} {location}")
        return 0

    names = list(args.names)
    if args.from_env_all:
        names += [name for name, _ in EXPECTED
                  if os.environ.get(name) and name not in names]

    failures = 0
    for name in names:
        value = os.environ.get(name, "")
        if not value:
            print(f"{name}: not in the environment — nothing to pin", file=sys.stderr)
            failures += 1
            continue
        store.set(name, value, actor="wizard/secret-pin")
        # Read it back from the store, not from the variable we just wrote: a pin that
        # cannot be read is not pinned.
        readback = store.get(name, actor="wizard/secret-pin")
        ok = readback == value
        print(f"{name}: pinned {mask(value)} → read-back {'ok' if ok else 'MISMATCH'}")
        if not ok:
            failures += 1

    store.save()
    for name in names:
        if os.environ.get(name):
            print(
                f"  note: {name} is still set in the environment; the store now owns it, "
                "so the variable can be retired when convenient"
            )
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
