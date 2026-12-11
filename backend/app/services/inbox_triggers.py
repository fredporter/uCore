"""Reviewed Inbox triggers (ac963 S7), modelled on Gate B bindings.

Bindings are trusted configuration in ``$UDOS_HOME/config/inbox-triggers.json``,
default-deny: an arrival event can never name a recipe, its permissions, or a
destination Binder - it can only match a reviewed binding that already
exists for (owner, exact recipe version hash). Admission goes through
``start_workflow_run`` with the deterministic key ``inbox:{item_id}:{version}``
and ``correlation_id=item_id``; replay/restart converges on one run (Gate A).
Pausing a binding stops future admission (suppression receipt, Gate-B style).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.settings import settings

IDENTIFIER = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
HASH = re.compile(r"^[0-9a-f]{64}$")


class TriggerError(ValueError):
    """Raised when trigger configuration is not trustworthy."""


@dataclass(frozen=True)
class InboxTrigger:
    trigger_id: str
    owner: str
    workflow_id: str
    recipe_version_hash: str
    enabled: bool = True


def default_triggers_path() -> Path:
    return settings.udos_home / "config" / "inbox-triggers.json"


def _require(value: Any, name: str, pattern: re.Pattern[str]) -> str:
    text = str(value or "")
    if not pattern.match(text):
        raise TriggerError(f"{name} is invalid: {text!r}")
    return text


def load_triggers(path: Path | None = None) -> list[InboxTrigger]:
    """Load bindings; a missing file is a valid default-deny state."""
    target = path or default_triggers_path()
    if not target.exists():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TriggerError(f"triggers unreadable: {exc}") from exc
    entries = payload.get("triggers") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise TriggerError("triggers file must contain a 'triggers' list")
    triggers: list[InboxTrigger] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise TriggerError("each trigger must be an object")
        triggers.append(
            InboxTrigger(
                trigger_id=_require(entry.get("trigger_id"), "trigger_id", IDENTIFIER),
                owner=_require(entry.get("owner"), "owner", IDENTIFIER),
                workflow_id=_require(entry.get("workflow_id"), "workflow_id", IDENTIFIER),
                recipe_version_hash=_require(entry.get("recipe_version_hash"), "recipe_version_hash", HASH),
                enabled=bool(entry.get("enabled", True)),
            )
        )
    return triggers


def save_triggers(triggers: list[InboxTrigger], path: Path | None = None) -> Path:
    target = path or default_triggers_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"triggers": [
        {"trigger_id": t.trigger_id, "owner": t.owner, "workflow_id": t.workflow_id,
         "recipe_version_hash": t.recipe_version_hash, "enabled": t.enabled}
        for t in triggers
    ]}
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def upsert_trigger(triggers: list[InboxTrigger], trigger: InboxTrigger) -> list[InboxTrigger]:
    rest = [t for t in triggers if t.trigger_id != trigger.trigger_id]
    rest.append(trigger)
    return rest


def set_enabled(triggers: list[InboxTrigger], trigger_id: str, enabled: bool) -> list[InboxTrigger]:
    return [
        InboxTrigger(t.trigger_id, t.owner, t.workflow_id, t.recipe_version_hash, enabled)
        if t.trigger_id == trigger_id else t
        for t in triggers
    ]


async def admit_on_arrival(
    manager,
    *,
    owner: str,
    item_id: str,
    triggers: list[InboxTrigger] | None = None,
    store=None,
) -> dict[str, Any]:
    """Admit the reviewed recipe run for one arrival, or record suppression.

    Event data (item_id only) can never select the workflow: the binding
    names the workflow and the exact recipe version hash; a workflow whose
    stored hash differs does not run.
    """
    from app.flow.workflow_api import start_workflow_run
    from app.services.inbox_store import InboxStore

    bindings = triggers if triggers is not None else load_triggers()
    project = store or InboxStore()
    record = project.get_item(owner, item_id)
    if record is None:
        return {"status": "suppressed", "reason": "item_not_found", "item_id": item_id}
    candidates = [t for t in bindings if t.owner == owner]
    if not candidates:
        return {"status": "suppressed", "reason": "unmatched", "item_id": item_id}
    enabled = [t for t in candidates if t.enabled]
    if not enabled:
        return {"status": "suppressed", "reason": "disabled", "item_id": item_id, "trigger_id": candidates[0].trigger_id}
    binding = enabled[0]
    workflow = manager.get_workflow(binding.workflow_id, owner=owner)
    if workflow is None:
        return {"status": "failed", "reason": "workflow_not_found", "item_id": item_id, "trigger_id": binding.trigger_id}
    if (workflow.get("recipe_version_hash") or "") != binding.recipe_version_hash:
        return {"status": "suppressed", "reason": "version_mismatch", "item_id": item_id, "trigger_id": binding.trigger_id}
    version = binding.recipe_version_hash[:8]
    run = await start_workflow_run(
        manager,
        workflow,
        binding.workflow_id,
        owner,
        idempotency_key=f"inbox:{item_id}:{version}",
        source="inbox",
        correlation_id=item_id,
        run_input={"FILE": item_id},
    )
    project.update_item(owner, item_id, run_id=run["run_id"], error=None)
    return {
        "status": "admitted",
        "item_id": item_id,
        "trigger_id": binding.trigger_id,
        "run_id": run["run_id"],
        "recipe_version": version,
    }
