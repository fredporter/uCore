"""uCore test configuration."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure backend/ and repo root are on sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Job-level vault roots are deployment configuration, not test input. CI sets
# UDOS_VAULT_ROOT/UDOS_SHARED_ROOT/UDOS_PUBLIC_ROOT for the whole backend job;
# left in place they silently outrank fixtures that pin tmp_path roots (the
# personal-vault alias is UDOS_VAULT_ROOT first, so UDOS_USER_VAULT_ROOT never
# wins). Drop them per test; tests that exercise env precedence set what they
# need via monkeypatch before constructing Settings().
_VAULT_ENV_NAMES = (
    "UDOS_VAULT_ROOT",
    "UDOS_USER_VAULT_ROOT",
    "UDOS_SHARED_ROOT",
    "UDOS_PUBLIC_ROOT",
)


@pytest.fixture(autouse=True)
def _isolate_vault_root_env(monkeypatch):
    for name in _VAULT_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    yield


@pytest.fixture(scope="session", autouse=True)
def register_test_hello_world_skill():
    """Provide the documented hello-world API fixture without shipping it."""
    from app.skills import registry
    from app.skills.base import BaseSkill, SkillMeta, SkillParam

    class HelloWorldTestSkill(BaseSkill):
        meta = SkillMeta(
            id="hello-world",
            name="Hello World test fixture",
            category="general",
            params=[SkillParam(name="name", required=False, default="World")],
        )

        async def run(self, **kwargs) -> dict:
            return {
                "success": True,
                "message": f"Hello, {kwargs.get('name', 'World')}!",
            }

    previous_registry = registry._registry
    previous_loaded = registry._loaded
    registry._registry = registry._discover()
    registry._registry["hello-world"] = HelloWorldTestSkill()
    registry._loaded = True
    yield
    registry._registry = previous_registry
    registry._loaded = previous_loaded
