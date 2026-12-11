"""Advanced tools / Wizard workspace catalogue projection (K13, card ``3f392``).

One read-only projection over the inventories that already exist -- the
A06 skills registry, the reviewed app catalogue, the recipe contracts and
the K09 capability matrix -- so the Wizard workspace can label every tool
with an explicit ``capability`` / ``effect`` / ``status`` instead of
implying that a preview is runnable. This module adds no registry, store,
scheduler, executor or route of its own; runnability is always derived
from the owning contract:

* skills are ``runnable`` only when the registry lists them enabled and
  they are not developer-lane (developer-lane skills publish nothing and
  stay denied in user scope);
* catalogue applications keep the resolver's own state -- a
  ``discovered-unqualified`` entry is never presented as installable;
* surface recipes point at their working owner surface (the F06
  disposition) and never at sample state;
* retired arbitrary development execution is labelled ``retired`` with
  its external-development owner -- listing it must never resurrect it.

Visibility follows the K09 split: human-role capability is authority,
the ``advancedView`` preference is display only. Sonic Screwdriver and
BitChat are ordinary user surfaces and are therefore never marked
advanced-gated here. Pure module: every input is injected, so the
projection is testable without a host, an identity store or the network.
"""

from __future__ import annotations

from typing import Any

SCHEMA = "ucore.advanced-tools/1"

STATUSES = (
    "runnable",
    "disabled",
    "unqualified",
    "preview",
    "reference",
    "unsupported",
    "retired",
)

EFFECTS = ("read", "write", "destructive", "none")

CAP_MANAGE_APPLICATIONS = "manage_applications"
CAP_DIRECT_GOOGLE = "direct_google"
CAP_SYSTEM_ADMIN = "system_admin"
CAP_LOCAL_OLLAMA = "local_ollama"
CAP_OPEN_HOOD = "open_hood"
CAP_EVERYONE = "authenticated-user"

RECIPE_DESTINATIONS: dict[str, str] = {
    "task-list": "/workflow?tab=tasks",
    "authoring-workbench": "/workflow?tab=editor",
    "prose-document": "/documentation?tab=wiki",
    "card-matrix": "/",
    "settings-form": "/system?tab=preferences",
    "story-form": "/setup",
    "system-page": "/server",
    "alerts-suite": "/workflow?tab=queue",
    "teletext-mode7": "/ucode?tab=teletext",
    "terminal-ansi": "/ucode?tab=terminal",
}

RECIPE_TITLES: dict[str, str] = {
    "task-list": "Task list",
    "authoring-workbench": "Authoring workbench",
    "prose-document": "Prose document",
    "card-matrix": "Card matrix",
    "settings-form": "Settings form",
    "story-form": "Story form",
    "system-page": "System page",
    "alerts-suite": "Alerts suite",
    "teletext-mode7": "Teletext Mode 7",
    "terminal-ansi": "Terminal ANSI",
}

RECIPE_LIVE_VIEWS = frozenset(
    {"task-list", "authoring-workbench", "card-matrix", "system-page"}
)


def _row(
    *,
    entry_id: str,
    kind: str,
    title: str,
    description: str,
    owner: str,
    capability: str,
    effect: str,
    status: str,
    destination: str | None = None,
    detail: str = "",
    provenance: str = "",
) -> dict[str, Any]:
    return {
        "id": entry_id,
        "kind": kind,
        "title": title,
        "description": description,
        "owner": owner,
        "capability": capability,
        "effect": effect if effect in EFFECTS else "none",
        "status": status if status in STATUSES else "reference",
        "destination": destination,
        "detail": detail,
        "provenance": provenance,
    }


def _skill_effect(skill: dict[str, Any]) -> str:
    risk = str(skill.get("risk") or "").strip().casefold()
    if risk in EFFECTS:
        return risk
    category = str(skill.get("category") or "").strip().casefold()
    if category in ("mutating", "write"):
        return "write"
    if category == "destructive":
        return "destructive"
    return "read"


def skill_rows(skills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Project A06 registry skills (``GET /api/skills`` shape) to rows.

    Developer-lane skills are excluded from the user catalogue entirely:
    they publish nothing (A06 D2) and the registry denies them in user
    scope, so listing them as runnable would be a false claim.
    """
    rows: list[dict[str, Any]] = []
    for skill in skills or []:
        if not isinstance(skill, dict):
            continue
        if str(skill.get("lane") or "").strip().casefold() == "developer":
            continue
        skill_id = str(skill.get("id") or "")
        if not skill_id:
            continue
        enabled = skill.get("enabled") is not False
        effect = _skill_effect(skill)
        if not enabled:
            status = "disabled"
            detail = (
                "Disabled in the skills registry; source and preferences "
                "are retained. Re-enable from Settings → Skills."
            )
        elif str(skill.get("output_kind") or "") == "draft":
            status = "preview"
            detail = "Draft output only (validation: not-run)."
        else:
            status = "runnable"
            detail = (
                "Runs through the governed skills registry; mutating "
                "skills require explicit confirmation."
                if effect in ("write", "destructive")
                else "Runs through the governed skills registry."
            )
        rows.append(
            _row(
                entry_id=f"skill:{skill_id}",
                kind="skill",
                title=str(skill.get("name") or skill_id),
                description=str(skill.get("description") or ""),
                owner=str(skill.get("owner") or "uCore"),
                capability=CAP_EVERYONE,
                effect=effect,
                status=status,
                destination="/system?tab=skills",
                detail=detail,
                provenance=(
                    f"{skill.get('provenance') or 'builtin'}"
                    f" · v{skill.get('version') or '1.0.0'}"
                    f" · {skill.get('review_status') or 'reviewed'}"
                ),
            )
        )
    return rows


def application_rows(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Project reviewed catalogue applications with the resolver's state."""
    rows: list[dict[str, Any]] = []
    for entry in entries or []:
        if not isinstance(entry, dict) or entry.get("type") != "application":
            continue
        entry_id = str(entry.get("id") or "")
        if not entry_id:
            continue
        state = str(entry.get("state") or "")
        review = str(entry.get("review_status") or "")
        if review == "discovered-unqualified":
            status = "unqualified"
            detail = (
                "Discovered but not yet qualified for installation; "
                "no install action is offered."
            )
        elif state in ("provided-by-host", "ready"):
            status = "runnable"
            detail = f"On this host ({state}); uCore does not install a second copy."
        elif state:
            status = "reference"
            detail = f"Resolver state on this host: {state}."
        else:
            status = "reference"
            detail = "Reviewed catalogue entry; host state not resolved here."
        rows.append(
            _row(
                entry_id=f"app:{entry_id}",
                kind="application",
                title=str(entry.get("name") or entry_id),
                description=str(entry.get("description") or ""),
                owner=str(entry.get("owner") or "uCore"),
                capability=CAP_MANAGE_APPLICATIONS,
                effect="none",
                status=status,
                destination="/snackbar?tab=apps",
                detail=detail,
                provenance=(
                    f"{entry.get('licence') or 'licence unknown'}"
                    f" · {review or 'review unknown'}"
                ),
            )
        )
    return rows


def recipe_rows() -> list[dict[str, Any]]:
    """Surface recipes: reusable compositions owned by working surfaces."""
    rows: list[dict[str, Any]] = []
    for recipe_id, destination in RECIPE_DESTINATIONS.items():
        live = recipe_id in RECIPE_LIVE_VIEWS
        rows.append(
            _row(
                entry_id=f"recipe:{recipe_id}",
                kind="recipe",
                title=RECIPE_TITLES.get(recipe_id, recipe_id),
                description=(
                    "Reusable USX/GridCore composition mounted by its "
                    "working owner surface."
                    if live
                    else "Reusable USX/GridCore composition; the working "
                    "owner surface carries the live behaviour."
                ),
                owner="uCore surfaces",
                capability=CAP_EVERYONE,
                effect="none",
                status="preview" if live else "reference",
                destination=destination,
                detail=(
                    "Opens the owning working surface; no sample records "
                    "are injected."
                    if live
                    else "Inspectable contract; open the owning surface "
                    "to use the working feature."
                ),
                provenance="F06 recipe disposition",
            )
        )
    return rows


def workflow_rows() -> list[dict[str, Any]]:
    """Reviewed engineering/Google workflows with their real contracts."""
    return [
        _row(
            entry_id="workflow:google-workspace",
            kind="workflow",
            title="Google Workspace collections",
            description=(
                "Account-scoped Google collections (Tasks, Contacts, "
                "Notes, mail, calendar) through the signed-in profile."
            ),
            owner="Connections engine",
            capability=CAP_DIRECT_GOOGLE,
            effect="read",
            status="reference",
            destination="/google",
            detail=(
                "Direct-cloud access requires the direct_google "
                "capability (Sorcerer/Wizard); account data stays "
                "provider-owned until explicitly imported into a "
                "chosen Binder/Vault scope."
            ),
            provenance="K04/K05 sync contracts",
        ),
        _row(
            entry_id="workflow:google-studio-grounding",
            kind="workflow",
            title="Google AI Studio grounded search",
            description=(
                "Gemini grounded web synthesis tester in the Google "
                "workspace AI Studio tab."
            ),
            owner="Google Studio surface",
            capability=CAP_DIRECT_GOOGLE,
            effect="read",
            status="unsupported",
            destination="/google?tab=studio",
            detail=(
                "The surface calls POST /api/google/grounded-search, "
                "which has no backend route in this build; no run is "
                "offered here."
            ),
            provenance="GoogleStudioSurface (frontend)",
        ),
        _row(
            entry_id="workflow:google-studio-code",
            kind="workflow",
            title="Google AI Studio code sandbox",
            description=(
                "Python code execution console in the Google workspace "
                "AI Studio tab."
            ),
            owner="Google Studio surface",
            capability=CAP_DIRECT_GOOGLE,
            effect="none",
            status="unsupported",
            destination="/google?tab=studio",
            detail=(
                "The surface calls POST /api/google/code/execute, which "
                "has no backend route in this build. Arbitrary code "
                "execution requires its own provider/capability/scope "
                "qualification and is not offered here."
            ),
            provenance="GoogleStudioSurface (frontend)",
        ),
        _row(
            entry_id="workflow:engineering-reconcile",
            kind="workflow",
            title="Engineering round recovery",
            description=(
                "Requeues verified abandoned managed Engineering rounds "
                "(daily maintenance skill)."
            ),
            owner="uEngineering (external tooling)",
            capability=CAP_SYSTEM_ADMIN,
            effect="write",
            status="reference",
            destination="/system?tab=skills",
            detail=(
                "Runs as the governed engineering_reconcile skill "
                "(explicit confirmation); hosts without uEngineering "
                "report installed:false. The skill row carries the "
                "runnable label."
            ),
            provenance="skill:engineering_reconcile",
        ),
        _row(
            entry_id="workflow:device-research",
            kind="workflow",
            title="Device research report",
            description=(
                "Read-only report of device capability coverage, "
                "per-record research gaps and dangling bindings."
            ),
            owner="Knowledge services",
            capability=CAP_EVERYONE,
            effect="read",
            status="reference",
            destination="/system?tab=skills",
            detail=(
                "Read-only; nothing is written. Runs as the governed "
                "device_research skill."
            ),
            provenance="skill:device_research",
        ),
        _row(
            entry_id="workflow:curation-pipeline",
            kind="workflow",
            title="Content curation pipeline (dry-run)",
            description=(
                "Inventory, normalise, classify, reconcile and "
                "validate an explicitly selected batch; dry-run only."
            ),
            owner="Curation pipeline (K10)",
            capability=CAP_EVERYONE,
            effect="read",
            status="reference",
            destination="/system?tab=skills",
            detail=(
                "Dry-run writes nothing; stage skills curate_* are "
                "runnable through the registry. Canon/seed writes "
                "stay with their K03/K09 owners."
            ),
            provenance="K10 ucore.curation/1",
        ),
        _row(
            entry_id="workflow:sonic-screwdriver",
            kind="workflow",
            title="Sonic Screwdriver",
            description=(
                "Bootable USB preparation, recovery and hardware "
                "revival for recycled machines."
            ),
            owner="Sonic Screwdriver",
            capability=CAP_EVERYONE,
            effect="write",
            status="reference",
            destination="/sonic",
            detail=(
                "Ordinary user surface: visible in normal mode, never "
                "advanced-gated. Destructive media operations keep "
                "their own confirmations; Apple Silicon uses native "
                "macOS, never a Linux install."
            ),
            provenance="Normal user surface",
        ),
        _row(
            entry_id="workflow:bitchat",
            kind="workflow",
            title="BitChat",
            description="Nearby same-server messaging and local networking.",
            owner="BitChat",
            capability=CAP_EVERYONE,
            effect="write",
            status="reference",
            destination="/bitchat",
            detail=(
                "Ordinary user surface: visible in normal mode, never "
                "advanced-gated. Messages become tasks or Binder "
                "evidence only through explicit user actions."
            ),
            provenance="Normal user surface (K15)",
        ),
        _row(
            entry_id="workflow:retired-execution",
            kind="workflow",
            title="Arbitrary development execution (retired)",
            description=(
                "Generic host shell, in-app repository IDE and "
                "development-agent execution."
            ),
            owner="External development",
            capability=CAP_OPEN_HOOD,
            effect="none",
            status="retired",
            destination=None,
            detail=(
                "Retired: POST /api/exec answers 410 "
                "(generic_execution_retired) and developer mutations "
                "answer retired without starting managers. External "
                "IDEs own host shell and repository commands; this "
                "catalogue never re-offers them."
            ),
            provenance="F04 retirement (410)",
        ),
        _row(
            entry_id="workflow:developer-inspection",
            kind="workflow",
            title="Repository inspection (read-only)",
            description=(
                "Read-only repository listing, file preview, search "
                "and historical conversation/operation records."
            ),
            owner="External development",
            capability=CAP_OPEN_HOOD,
            effect="read",
            status="reference",
            destination=None,
            detail=(
                "Inspection only: external IDEs do the modifying. "
                "Read routes stay available; every mutation route "
                "is retired (see above)."
            ),
            provenance="F04 read-only inspection",
        ),
    ]


def build_catalogue(
    *,
    skills: list[dict[str, Any]] | None = None,
    applications: list[dict[str, Any]] | None = None,
    capabilities: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Assemble the K13 projection from injected inventories."""
    caps = capabilities or {}
    rows: list[dict[str, Any]] = []
    rows.extend(workflow_rows())
    rows.extend(skill_rows(list(skills or [])))
    rows.extend(application_rows(list(applications or [])))
    rows.extend(recipe_rows())

    for row in rows:
        capability = row["capability"]
        row["available"] = bool(
            capability == CAP_EVERYONE or caps.get(capability)
        )

    return {
        "schema": SCHEMA,
        "counts": {
            "workflow": sum(1 for r in rows if r["kind"] == "workflow"),
            "skill": sum(1 for r in rows if r["kind"] == "skill"),
            "application": sum(1 for r in rows if r["kind"] == "application"),
            "recipe": sum(1 for r in rows if r["kind"] == "recipe"),
            "total": len(rows),
            "runnable": sum(1 for r in rows if r["status"] == "runnable"),
            "retired": sum(1 for r in rows if r["status"] == "retired"),
            "unsupported": sum(1 for r in rows if r["status"] == "unsupported"),
        },
        "capabilities": dict(caps),
        "entries": rows,
    }
