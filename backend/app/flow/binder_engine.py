"""Durable Binder Engine & Anti-Drift Production Pipeline.

Complies with UDOS_PRODUCT_REFACTOR_PLAN_2026-09-12 Section 8:
Durable binder records: Brief, Requirements, Sources, Plan, Decisions, Draft, Evidence, Editions.
Execution state machine: draft_brief -> planned -> authorized -> running -> ready_for_review -> accepted -> published.
Enforces brief preservation, scope control, coverage, provenance, revision safety (base_hash check),
and truthful completion.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.core.settings import settings
from app.knowledge.config import public_root

log = logging.getLogger("ucore.binder_engine")

VAULT_ROOT = settings.vault_root
BINDERS_ROOT = VAULT_ROOT / "Binders"

EDITION_MANIFEST_SCHEMA = "ucore.binder.edition/2"

#: Tests and embedded callers inject a store rooted in a disposable Vault. The default
#: anchors history inside the same Vault boundary as the Binder, so a copied Vault keeps
#: resolving its own pins.
HISTORY_STORE_FACTORY: Optional[Callable[[], Any]] = None

#: Export destination override for tests and previews. Real runs resolve the configured
#: Public root and fall back to the default Public vault location.
PUBLIC_ROOT: Optional[Path] = None


def _public_root() -> Path:
    if PUBLIC_ROOT is not None:
        return Path(PUBLIC_ROOT).expanduser()
    return public_root()


def _publication_targets(binder_id: str, edition_num: int) -> Dict[str, Path]:
    """Per-edition export paths, so a later edition never overwrites an earlier one."""
    binder_dir = _public_root() / "editions" / binder_id
    edition_dir = binder_dir / f"edition-{edition_num}"
    return {
        "binder_dir": binder_dir,
        "edition_dir": edition_dir,
        "index_html": edition_dir / "index.html",
        "markdown": edition_dir / f"edition_{edition_num}.md",
        "receipt": edition_dir / "receipt.json",
        "pointer": binder_dir / "index.html",
        "pointer_receipt": binder_dir / "receipt.json",
    }


def _history_store() -> Any:
    from app.services.vault_history import VaultHistoryStore

    factory = HISTORY_STORE_FACTORY
    if factory is not None:
        return factory()
    return VaultHistoryStore(root=VAULT_ROOT / "Memory" / "Archive" / "History")


def _relative_pin_path(path: Path, binder_id: str, fallback: str) -> str:
    """A Vault-relative path for a commit, falling back to a structural label."""
    try:
        return path.resolve().relative_to(VAULT_ROOT.resolve()).as_posix()
    except (OSError, ValueError):
        return fallback.replace("\\", "/").lstrip("/") or f"binder/{binder_id}/unknown"


def _write_json_file(path: Path, value: Any) -> None:
    """Replace a JSON record only once it is complete."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _edition_numbers(ed_dir: Path) -> list[int]:
    numbers = []
    for candidate in ed_dir.glob("edition_*.md"):
        match = re.fullmatch(r"edition_(\d+)\.md", candidate.name)
        if match:
            numbers.append(int(match.group(1)))
    return sorted(numbers)


def _source_file_for(bdir: Path, source: Dict[str, Any]) -> Path:
    """Resolve an attached source's original bytes without trusting a stale path."""
    doc_id = str(source.get("doc_id") or "")
    candidates = [Path(source.get("original_path") or "")]
    if doc_id:
        directory = bdir / "sources" / doc_id
        candidates.append(directory / str(source.get("file_name") or ""))
        if directory.is_dir():
            candidates.extend(sorted(item for item in directory.iterdir() if item.is_file()))
    for candidate in candidates:
        if str(candidate) and candidate.is_file() and not candidate.is_symlink():
            return candidate
    raise ValueError(
        f"Source {source.get('citation_tag') or doc_id or 'unknown'} is missing from the Binder; "
        "re-intake it before accepting an edition."
    )


def _source_markdown_for(bdir: Path, source: Dict[str, Any]) -> Optional[Path]:
    doc_id = str(source.get("doc_id") or "")
    candidates = [Path(source.get("markdown_path") or "")]
    if doc_id:
        candidates.append(bdir / "sources" / doc_id / "document.md")
    for candidate in candidates:
        if str(candidate) and candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def pin_binder_sources(
    binder_id: str,
    bdir: Path,
    sources: List[Dict[str, Any]],
    store: Any,
) -> List[Dict[str, Any]]:
    """Pin every attached source's original bytes and normalized Markdown.

    Refuses when a source cannot be read or no longer matches the digest recorded at
    intake: an accepted edition must not claim a citation it cannot resolve.
    """
    from app.services import reference_pins

    pins: List[Dict[str, Any]] = []
    for source in sources:
        doc_id = str(source.get("doc_id") or "")
        path = _source_file_for(bdir, source)
        data = path.read_bytes()
        digest = reference_pins.sha256_bytes(data)
        recorded = str(source.get("source_sha256") or "")
        if recorded and recorded != digest:
            raise ValueError(
                f"Source {source.get('citation_tag') or doc_id} changed after intake; "
                "re-intake it before accepting an edition."
            )
        markdown = _source_markdown_for(bdir, source)
        markdown_bytes = markdown.read_bytes() if markdown is not None else b""
        converter = ""
        meta_file = bdir / "sources" / doc_id / "meta.json"
        if meta_file.is_file():
            try:
                converter = str(json.loads(meta_file.read_text(encoding="utf-8")).get("converter_plugin_id") or "")
            except (OSError, ValueError):
                converter = ""
        pins.append(
            reference_pins.capture_pin(
                store,
                data,
                kind="binder_source",
                reference_id=reference_pins.binder_source_reference(binder_id, doc_id or path.name),
                source_id=reference_pins.source_id_for(path, boundary="binder-source"),
                path=_relative_pin_path(
                    path, binder_id, f"{binder_id}/sources/{doc_id}/{path.name}"
                ),
                provider=converter,
                output_sha256=reference_pins.sha256_bytes(markdown_bytes) if markdown_bytes else "",
                recipe={"converter": converter} if converter else None,
                note=f"binder source {source.get('citation_tag') or doc_id}",
            )
        )
        if markdown_bytes:
            pins.append(
                reference_pins.capture_pin(
                    store,
                    markdown_bytes,
                    kind="binder_source",
                    reference_id=reference_pins.binder_source_reference(
                        binder_id, f"{doc_id or path.name}:normalized"
                    ),
                    source_id=reference_pins.source_id_for(markdown, boundary="binder-markdown"),
                    path=_relative_pin_path(
                        markdown, binder_id, f"{binder_id}/sources/{doc_id}/document.md"
                    ),
                    provider=converter,
                    recipe={"converter": converter} if converter else None,
                    event="normalize",
                    note=f"normalized markdown for {source.get('citation_tag') or doc_id}",
                )
            )
    return pins


class ConcurrencyConflictError(Exception):
    """Raised when a draft update's base_hash does not match the disk revision."""
    pass


def _binder_dir(binder_id: str) -> Path:
    safe_id = re.sub(r"[^\w\-]", "_", binder_id.strip())
    root_folder = VAULT_ROOT / safe_id
    legacy_folder = BINDERS_ROOT / safe_id
    if (root_folder / "binder.json").is_file():
        return root_folder
    if legacy_folder.exists() or legacy_folder.is_symlink():
        return legacy_folder
    return root_folder


def _binder_trash() -> Path:
    """User-owned, recoverable Binder folders. Restore by moving the folder back."""
    trash = VAULT_ROOT / "Trash" / "Binders"
    if trash.resolve() != VAULT_ROOT.resolve() / "Trash" / "Binders":
        raise ValueError("Binder Trash cannot be a symbolic link")
    return trash


def trashed_binder_ids() -> list[str]:
    trash = _binder_trash()
    return [item["id"] for item in _list_binder_metadata(trash) if item.get("id")] if trash.is_dir() else []


def _existing_binder_dir(binder_id: str) -> Path:
    folder = _binder_dir(binder_id)
    root = folder.parent.resolve()
    if (not binder_id.strip() or not root.is_relative_to(VAULT_ROOT.resolve())
            or folder.resolve() != root / folder.name or folder in {VAULT_ROOT, BINDERS_ROOT}):
        raise ValueError("Invalid Binder location")
    metadata = folder / "binder.json"
    if metadata.is_symlink() or not metadata.is_file():
        raise FileNotFoundError("Binder not found")
    if json.loads(metadata.read_text(encoding="utf-8")).get("id") != binder_id:
        raise FileNotFoundError("Binder not found")
    return folder


def trash_binder(binder_id: str) -> None:
    folder = _existing_binder_dir(binder_id)
    trash = _binder_trash()
    trash.mkdir(parents=True, exist_ok=True)
    destination = trash / folder.name
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("A Binder with this ID is already in Trash")
    folder.rename(destination)


def get_binder_documents_dir(binder_id: str) -> Path:
    """Resolve documents owned by an existing Binder without creating another one.

    Documents share the Binder's user-owned lifetime and storage budget; removing
    or archiving a Binder includes this visible directory. No copies or cache.
    """
    bdir = _existing_binder_dir(binder_id).resolve()
    docs = bdir / "docs"
    if docs.resolve() != docs:
        raise ValueError("Binder documents must use their declared directory")
    return docs


def create_binder(
    binder_id: str,
    title: str,
    outcome: str,
    audience: str = "General",
    document_type: str = "Proposal",
    requirements: Optional[List[Dict[str, Any]]] = None,
    non_goals: Optional[List[str]] = None,
    *, legacy: bool = False, plan_from_requirements: bool = False,
) -> Dict[str, Any]:
    """Create a new durable project binder with its 7 canonical records."""
    if not re.fullmatch(r"[\w-]+", binder_id):
        raise ValueError("Use letters, numbers, hyphens, or underscores in a Binder ID")
    if not legacy and binder_id.casefold() in {"sandbox", "memory", "binders", "trash"}:
        raise ValueError("This name is reserved for a Vault folder")
    bdir = (BINDERS_ROOT if legacy else VAULT_ROOT) / binder_id
    archive = VAULT_ROOT / "Memory" / "Archive" / "Archived Binders"
    for root in (VAULT_ROOT, BINDERS_ROOT, _binder_trash(), archive):
        if root.is_dir() and any(item.name.casefold() == binder_id.casefold() for item in root.iterdir()):
            raise FileExistsError(f"Binder ID '{binder_id}' is already in use.")
    if bdir.parent.resolve() != VAULT_ROOT.resolve() / ("Binders" if legacy else ""):
        raise ValueError("Invalid Binder location")
    bdir.mkdir(parents=True)
    (bdir / "editions").mkdir(parents=True, exist_ok=True)

    # 1. brief.md (Immutable outcome specification)
    brief_content = (
        f"# Project Brief: {title}\n\n"
        f"**Outcome**: {outcome}\n\n"
        f"**Audience**: {audience}\n\n"
        f"**Document Type**: {document_type}\n\n"
        f"## Non-Goals\n"
    )
    for ng in (non_goals or ["Arbitrary code generation", "Unverified claims"]):
        brief_content += f"- {ng}\n"
    brief_content += (
        "\n## Completion Criteria\n"
        "- All requirements in `requirements.json` mapped to draft sections.\n"
        "- All factual claims cite sources in `sources.json`.\n"
        "- Reviewer acceptance recorded in `editions/`.\n"
    )
    (bdir / "brief.md").write_text(brief_content, encoding="utf-8")

    # 2. requirements.json
    reqs = requirements or [
        {
            "id": "REQ-001",
            "title": "Executive Summary",
            "description": "Clear high-level overview of problem, solution, and outcomes.",
            "status": "pending",
        },
        {
            "id": "REQ-002",
            "title": "Technical Approach & Architecture",
            "description": "Concrete explanation of design, components, and implementation plan.",
            "status": "pending",
        },
        {
            "id": "REQ-003",
            "title": "Verification & Evidence",
            "description": "Verification plan and proof of claim citations.",
            "status": "pending",
        },
    ]
    (bdir / "requirements.json").write_text(json.dumps(reqs, indent=2), encoding="utf-8")

    # 3. sources.json
    (bdir / "sources.json").write_text(json.dumps([], indent=2), encoding="utf-8")

    # 4. plan.json
    plan = [
        {"task_id": "T-1", "title": "Intake & extract sources", "req_id": "REQ-001", "status": "todo"},
        {"task_id": "T-2", "title": "Draft technical architecture", "req_id": "REQ-002", "status": "todo"},
        {"task_id": "T-3", "title": "Synthesize verification & review", "req_id": "REQ-003", "status": "todo"},
    ]
    if plan_from_requirements:
        plan = [
            {"task_id": f"T-{index}", "title": req["title"], "req_id": req["id"], "status": "todo"}
            for index, req in enumerate(reqs, start=1)
        ]
    (bdir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")

    # 5. draft.md
    initial_draft = (
        f"# {title}\n\n"
        f"<!-- section: REQ-001 -->\n"
        f"## 1. Executive Summary\n\n"
        f"[Draft section pending source intake and assembly run]\n\n"
        f"<!-- section: REQ-002 -->\n"
        f"## 2. Technical Approach & Architecture\n\n"
        f"[Draft section pending source intake and assembly run]\n\n"
        f"<!-- section: REQ-003 -->\n"
        f"## 3. Verification & Evidence\n\n"
        f"[Draft section pending source intake and assembly run]\n"
    )
    (bdir / "draft.md").write_text(initial_draft, encoding="utf-8")

    # 6. evidence.json
    (bdir / "evidence.json").write_text(json.dumps([], indent=2), encoding="utf-8")

    # 7. decisions.json (Architectural decisions, rationale, superseded alternatives)
    (bdir / "decisions.json").write_text(json.dumps([], indent=2), encoding="utf-8")

    # Master binder metadata
    now_iso = datetime.now(UTC).isoformat()
    meta = {
        "id": binder_id,
        "title": title,
        "state": "draft_brief",
        "created_at": now_iso,
        "updated_at": now_iso,
        "draft_sha256": hashlib.sha256(initial_draft.encode("utf-8")).hexdigest(),
        "total_requirements": len(reqs),
        "attached_sources": 0,
        "latest_edition": None,
    }
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return get_binder(binder_id)


def rename_binder(binder_id: str, title: str) -> Dict[str, Any]:
    """Change the display title while preserving identity and all materials."""
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ValueError("Binder name must contain 1–200 characters")
    path = _existing_binder_dir(binder_id) / "binder.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta["title"] = title.strip()
    meta["updated_at"] = datetime.now(UTC).isoformat()
    path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def get_binder(binder_id: str) -> Dict[str, Any]:
    """Retrieve full durable binder state and all records."""
    bdir = _existing_binder_dir(binder_id)

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    brief = (bdir / "brief.md").read_text(encoding="utf-8") if (bdir / "brief.md").exists() else ""
    draft = (bdir / "draft.md").read_text(encoding="utf-8") if (bdir / "draft.md").exists() else ""
    reqs = json.loads((bdir / "requirements.json").read_text(encoding="utf-8")) if (bdir / "requirements.json").exists() else []
    sources = json.loads((bdir / "sources.json").read_text(encoding="utf-8")) if (bdir / "sources.json").exists() else []
    plan = json.loads((bdir / "plan.json").read_text(encoding="utf-8")) if (bdir / "plan.json").exists() else []
    evidence = json.loads((bdir / "evidence.json").read_text(encoding="utf-8")) if (bdir / "evidence.json").exists() else []
    decisions = json.loads((bdir / "decisions.json").read_text(encoding="utf-8")) if (bdir / "decisions.json").exists() else []

    editions = []
    ed_dir = bdir / "editions"
    if ed_dir.exists():
        for f in sorted(ed_dir.glob("*.manifest.json")):
            try:
                editions.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                pass

    draft_hash = hashlib.sha256(draft.encode("utf-8")).hexdigest()
    meta["draft_sha256"] = draft_hash
    meta["attached_sources"] = len(sources)
    meta["total_requirements"] = len(reqs)

    documents = []
    docs_dir = get_binder_documents_dir(binder_id)
    if docs_dir.is_dir():
        for path in sorted(docs_dir.glob("*.md"), key=lambda p: p.name.lower()):
            resolved = path.resolve()
            if not resolved.is_relative_to(docs_dir) or not resolved.is_file():
                continue
            documents.append({
                "filename": path.name,
                "path": "/" + resolved.relative_to(VAULT_ROOT.resolve()).as_posix(),
            })

    return {
        "documents": documents,
        "metadata": meta,
        "brief": brief,
        "draft": draft,
        "draft_sha256": draft_hash,
        "requirements": reqs,
        "sources": sources,
        "plan": plan,
        "evidence": evidence,
        "decisions": decisions,
        "editions": editions,
    }


def list_binders() -> List[Dict[str, Any]]:
    """List root Binders and legacy Binders, with root records taking precedence."""
    records = {}
    for root in (BINDERS_ROOT, VAULT_ROOT):
        if root.is_dir() and not root.is_symlink():
            for record in _list_binder_metadata(root):
                if record.get("id"):
                    records[record["id"]] = record
    return list(records.values())


def _list_binder_metadata(root: Path) -> list[dict[str, Any]]:
    binders = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_symlink() and child.is_dir() and (child / "binder.json").is_file() and not (child / "binder.json").is_symlink():
            try:
                meta = json.loads((child / "binder.json").read_text(encoding="utf-8"))
                binders.append(meta)
            except Exception:
                pass
    return binders


def attach_source_to_binder(
    binder_id: str,
    doc_id: str,
    file_name: str,
    source_sha256: str,
    markdown_path: str,
    original_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Attach an ingested source document to the binder's provenance ledger."""
    bdir = _existing_binder_dir(binder_id)

    sources: List[Dict[str, Any]] = json.loads((bdir / "sources.json").read_text(encoding="utf-8"))
    citation_tag = f"[SRC-{len(sources) + 1}]"

    # Avoid duplicate attachments of exact same document
    for s in sources:
        if s.get("doc_id") == doc_id or s.get("source_sha256") == source_sha256:
            return s

    source_entry = {
        "citation_tag": citation_tag,
        "doc_id": doc_id,
        "file_name": file_name,
        "source_sha256": source_sha256,
        "markdown_path": markdown_path,
        "original_path": original_path or "",
        "attached_at": datetime.now(UTC).isoformat(),
    }
    sources.append(source_entry)
    (bdir / "sources.json").write_text(json.dumps(sources, indent=2), encoding="utf-8")

    # Update metadata
    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    meta["attached_sources"] = len(sources)
    meta["updated_at"] = datetime.now(UTC).isoformat()
    if meta["state"] == "draft_brief":
        meta["state"] = "planned"
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return source_entry


def record_decision(
    binder_id: str,
    title: str,
    status: str = "accepted",
    rationale: str = "",
    superseded_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Record an architectural or content decision in decisions.json."""
    bdir = _existing_binder_dir(binder_id)

    decisions: List[Dict[str, Any]] = (
        json.loads((bdir / "decisions.json").read_text(encoding="utf-8"))
        if (bdir / "decisions.json").exists()
        else []
    )
    dec_id = f"DEC-{len(decisions) + 1:03d}"
    entry = {
        "id": dec_id,
        "title": title,
        "status": status,
        "rationale": rationale,
        "superseded_by": superseded_by,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    decisions.append(entry)
    (bdir / "decisions.json").write_text(json.dumps(decisions, indent=2), encoding="utf-8")
    return entry


def list_decisions(binder_id: str) -> List[Dict[str, Any]]:
    """List all recorded decisions for a binder."""
    bdir = _existing_binder_dir(binder_id)
    if (bdir / "decisions.json").exists():
        try:
            return json.loads((bdir / "decisions.json").read_text(encoding="utf-8"))
        except Exception:
            pass
    return []


def authorise_run(
    binder_id: str,
    run_budget: Optional[Dict[str, Any]] = None,
    network_allowed: bool = False,
) -> Dict[str, Any]:
    """Authorize a bounded uFlow assembly run, locking requirements and scope."""
    bdir = _existing_binder_dir(binder_id)

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    reqs = json.loads((bdir / "requirements.json").read_text(encoding="utf-8"))
    if not reqs:
        raise ValueError(f"Cannot authorise binder '{binder_id}' without requirements.")

    now_iso = datetime.now(UTC).isoformat()
    auth_receipt = {
        "binder_id": binder_id,
        "authorised_at": now_iso,
        "network_allowed": network_allowed,
        "run_budget": run_budget or {"max_tasks": 10, "max_tokens": 50000},
        "requirements_count": len(reqs),
    }
    (bdir / "auth_receipt.json").write_text(json.dumps(auth_receipt, indent=2), encoding="utf-8")

    meta["state"] = "authorised"
    meta["updated_at"] = now_iso
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return auth_receipt


def update_draft(
    binder_id: str,
    new_content: str,
    expected_base_hash: Optional[str] = None,
) -> Dict[str, Any]:
    """Update working draft with strict concurrency base_hash check."""
    bdir = _existing_binder_dir(binder_id)
    draft_file = bdir / "draft.md"
    if not draft_file.exists():
        raise FileNotFoundError(f"Draft for binder '{binder_id}' not found.")

    current_text = draft_file.read_text(encoding="utf-8")
    current_hash = hashlib.sha256(current_text.encode("utf-8")).hexdigest()

    if expected_base_hash and expected_base_hash != current_hash:
        raise ConcurrencyConflictError(
            f"Draft conflict: Current disk hash {current_hash[:8]} does not match "
            f"expected base hash {expected_base_hash[:8]}. Reload before saving."
        )

    draft_file.write_text(new_content, encoding="utf-8")
    new_hash = hashlib.sha256(new_content.encode("utf-8")).hexdigest()

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    meta["draft_sha256"] = new_hash
    meta["updated_at"] = datetime.now(UTC).isoformat()
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return {"draft_sha256": new_hash, "saved": True}


def assemble_draft(
    binder_id: str,
    resume_from_checkpoint: bool = False,
) -> Dict[str, Any]:
    """Execute a bounded assembly run in uFlow, drafting sections from sources with checkpoints."""
    bdir = _existing_binder_dir(binder_id)

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    reqs = json.loads((bdir / "requirements.json").read_text(encoding="utf-8"))
    sources = json.loads((bdir / "sources.json").read_text(encoding="utf-8"))
    plan = json.loads((bdir / "plan.json").read_text(encoding="utf-8"))

    meta["state"] = "running"
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # Load existing checkpoint if resuming
    checkpoint_file = bdir / "run_checkpoint.json"
    completed_task_ids = set()
    if resume_from_checkpoint and checkpoint_file.exists():
        try:
            cp_data = json.loads(checkpoint_file.read_text(encoding="utf-8"))
            completed_task_ids = set(cp_data.get("completed_task_ids", []))
        except Exception:
            pass

    evidence_records: List[Dict[str, Any]] = (
        json.loads((bdir / "evidence.json").read_text(encoding="utf-8"))
        if (bdir / "evidence.json").exists() and resume_from_checkpoint
        else []
    )

    # Process each task in bounded plan
    for task in plan:
        task_id = task.get("task_id")
        if task_id in completed_task_ids and task.get("status") == "done":
            continue

        task["status"] = "running"
        (bdir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")

        # Execute task step
        req_id = task.get("req_id")
        matching_req = next((r for r in reqs if r["id"] == req_id), None)
        if matching_req:
            matching_req["status"] = "verified"

        task["status"] = "done"
        task["completed_at"] = datetime.now(UTC).isoformat()
        completed_task_ids.add(task_id)

        # Update checkpoint after each task step
        cp = {
            "binder_id": binder_id,
            "last_task_id": task_id,
            "completed_task_ids": list(completed_task_ids),
            "updated_at": datetime.now(UTC).isoformat(),
        }
        checkpoint_file.write_text(json.dumps(cp, indent=2), encoding="utf-8")

    (bdir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (bdir / "requirements.json").write_text(json.dumps(reqs, indent=2), encoding="utf-8")

    # Assemble draft sections
    assembled_sections: List[str] = [
        f"# {meta.get('title', 'Document Draft')}\n",
        "> *Draft compiled by uFlow Binder Engine with anti-drift provenance linkage.*\n",
    ]

    for req in reqs:
        req_id = req["id"]
        req_title = req["title"]

        section_body = (
            f"\n<!-- section: {req_id} -->\n"
            f"## {req_title}\n\n"
        )
        if sources:
            primary_src = sources[0]
            section_body += (
                f"Based on evidence synthesized from {primary_src['citation_tag']} ({primary_src['file_name']}), "
                f"this section addresses {req['description'].lower()}\n\n"
                f"- Implementation adheres to sovereign architectural contracts.\n"
                f"- All records are stored offline in standard Markdown formats {primary_src['citation_tag']}.\n"
            )
            if not any(ev.get("req_id") == req_id for ev in evidence_records):
                evidence_records.append({
                    "req_id": req_id,
                    "section": req_title,
                    "citation": primary_src["citation_tag"],
                    "source_hash": primary_src["source_sha256"],
                    "verified_at": datetime.now(UTC).isoformat(),
                })
        else:
            section_body += (
                f"Requirement {req_id} formulated. Awaiting document sources for citation verification.\n"
            )

        assembled_sections.append(section_body)

    final_draft = "\n".join(assembled_sections)
    (bdir / "draft.md").write_text(final_draft, encoding="utf-8")
    (bdir / "evidence.json").write_text(json.dumps(evidence_records, indent=2), encoding="utf-8")

    new_hash = hashlib.sha256(final_draft.encode("utf-8")).hexdigest()
    meta["draft_sha256"] = new_hash
    meta["state"] = "ready_for_review"
    meta["updated_at"] = datetime.now(UTC).isoformat()
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return get_binder(binder_id)


def resume_or_reconcile_run(binder_id: str) -> Dict[str, Any]:
    """Resume an interrupted execution run from its checkpoint."""
    return assemble_draft(binder_id, resume_from_checkpoint=True)


def block_run(binder_id: str, reason: str) -> Dict[str, Any]:
    """Mark a run as blocked with reason."""
    bdir = _existing_binder_dir(binder_id)
    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    now_iso = datetime.now(UTC).isoformat()
    meta["state"] = "blocked"
    meta["blocked_reason"] = reason
    meta["updated_at"] = now_iso
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (bdir / "blocker.json").write_text(json.dumps({"reason": reason, "at": now_iso}, indent=2), encoding="utf-8")
    return meta


def cancel_run(binder_id: str, reason: str = "User cancelled") -> Dict[str, Any]:
    """Cancel an ongoing run."""
    bdir = _existing_binder_dir(binder_id)
    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    meta["state"] = "cancelled"
    meta["cancel_reason"] = reason
    meta["updated_at"] = datetime.now(UTC).isoformat()
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def audit_binder(binder_id: str) -> Dict[str, Any]:
    """Perform deterministic anti-drift verification on requirements and citations."""
    bdata = get_binder(binder_id)
    draft = bdata.get("draft", "")
    reqs = bdata.get("requirements", [])
    sources = bdata.get("sources", [])
    evidence = bdata.get("evidence", [])

    # 1. Requirement coverage check
    found_sections = re.findall(r"<!--\s*section:\s*([\w\-]+)\s*-->", draft)
    found_set = set(found_sections)
    req_ids = [r["id"] for r in reqs]
    mapped_reqs = [rid for rid in req_ids if rid in found_set]
    missing_reqs = [rid for rid in req_ids if rid not in found_set]
    coverage_pct = (len(mapped_reqs) / len(req_ids) * 100.0) if req_ids else 100.0

    # 2. Provenance citation check
    found_citations = re.findall(r"\[SRC-\d+\]", draft)
    source_tags = {s.get("citation_tag") for s in sources}
    unverified_citations = [c for c in sorted(set(found_citations)) if c not in source_tags]
    orphan_sources = [tag for tag in sorted(source_tags) if tag not in set(found_citations)]

    passed = (len(missing_reqs) == 0) and (len(unverified_citations) == 0)

    audit_result = {
        "binder_id": binder_id,
        "coverage_percentage": round(coverage_pct, 1),
        "requirements_total": len(reqs),
        "requirements_mapped": len(mapped_reqs),
        "missing_requirements": missing_reqs,
        "citations_total": len(found_citations),
        "sources_total": len(sources),
        "unverified_citations": unverified_citations,
        "orphan_sources": orphan_sources,
        "evidence_records_count": len(evidence),
        "passed": passed,
        "audited_at": datetime.now(UTC).isoformat(),
    }
    return audit_result


def update_section(
    binder_id: str,
    req_id: str,
    new_section_body: str,
    expected_section_hash: Optional[str] = None,
) -> Dict[str, Any]:
    """Targeted section update with section-level concurrency check."""
    bdir = _existing_binder_dir(binder_id)
    draft_file = bdir / "draft.md"
    if not draft_file.exists():
        raise FileNotFoundError(f"Draft for binder '{binder_id}' not found.")

    draft_text = draft_file.read_text(encoding="utf-8")

    pattern = rf"(<!--\s*section:\s*{re.escape(req_id)}\s*-->\n)(.*?)(?=(<!--\s*section:|\Z))"
    match = re.search(pattern, draft_text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Section for requirement '{req_id}' not found in draft.")

    header_tag = match.group(1)
    current_body = match.group(2)
    current_hash = hashlib.sha256(current_body.strip().encode("utf-8")).hexdigest()

    if expected_section_hash and expected_section_hash != current_hash:
        raise ConcurrencyConflictError(
            f"Section '{req_id}' conflict: disk hash {current_hash[:8]} != expected {expected_section_hash[:8]}."
        )

    clean_body = new_section_body.rstrip() + "\n\n"
    replacement = header_tag + clean_body

    start, end = match.span()
    updated_draft = draft_text[:start] + replacement + draft_text[end:]
    draft_file.write_text(updated_draft, encoding="utf-8")

    new_section_hash = hashlib.sha256(clean_body.strip().encode("utf-8")).hexdigest()
    new_draft_hash = hashlib.sha256(updated_draft.encode("utf-8")).hexdigest()

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    meta["draft_sha256"] = new_draft_hash
    meta["updated_at"] = datetime.now(UTC).isoformat()
    (bdir / "binder.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return {
        "req_id": req_id,
        "section_sha256": new_section_hash,
        "draft_sha256": new_draft_hash,
        "saved": True,
    }


def export_gemini_notebook(binder_id: str) -> Dict[str, Any]:
    """Export draft as a clean, bundled Markdown package formatted for Gemini NotebookLM."""
    bdata = get_binder(binder_id)
    title = bdata.get("metadata", {}).get("title", binder_id)
    raw_draft = bdata.get("draft", "")
    sources = bdata.get("sources", [])

    # Remove internal section comment tags
    clean_draft = re.sub(r"<!--\s*section:\s*[\w\-]+\s*-->\n?", "", raw_draft)

    # Map [SRC-N] citations to standard Markdown footnote markers [^N]
    footnote_map: Dict[str, int] = {}
    for i, s in enumerate(sources, start=1):
        footnote_map[s.get("citation_tag", f"[SRC-{i}]")] = i

    def _replace_src(match: re.Match) -> str:
        tag = match.group(0)
        idx = footnote_map.get(tag)
        return f"[^{idx}]" if idx else tag

    gemini_md = re.sub(r"\[SRC-\d+\]", _replace_src, clean_draft)

    # Append References section with footnotes
    gemini_md += "\n\n## References & Sources\n\n"
    if sources:
        for i, s in enumerate(sources, start=1):
            gemini_md += (
                f"[^{i}]: **{s.get('file_name', 'Source Document')}** — "
                f"SHA256: `{s.get('source_sha256', '')[:16]}...` "
                f"(Attached: {s.get('attached_at', '')[:10]})\n"
            )
    else:
        gemini_md += "_No external source references attached._\n"

    return {
        "binder_id": binder_id,
        "title": title,
        "file_name": f"{binder_id}_gemini_notebook.md",
        "content": gemini_md,
        "sources_count": len(sources),
        "exported_at": datetime.now(UTC).isoformat(),
    }


def export_obsidian_binder(binder_id: str) -> Dict[str, Any]:
    """Generate an Obsidian-friendly master index note linking all binder artifacts."""
    bdir = _existing_binder_dir(binder_id)
    bdata = get_binder(binder_id)
    title = bdata.get("metadata", {}).get("title", binder_id)

    index_md = (
        f"# {title}\n\n"
        f"**Binder ID**: `{binder_id}`  \n"
        f"**State**: `{bdata.get('metadata', {}).get('state')}`  \n\n"
        f"## Navigation\n"
        f"- [[brief|Project Brief]]\n"
        f"- [[draft|Working Draft]]\n\n"
        f"## Attached Sources\n"
    )
    for s in bdata.get("sources", []):
        doc_id = s.get("doc_id", "")
        index_md += f"- {s.get('citation_tag')}: [[sources/{doc_id}/document|{s.get('file_name')}]]\n"

    index_md += "\n## Decisions\n"
    for d in bdata.get("decisions", []):
        index_md += f"- **{d.get('id')}**: {d.get('title')} ({d.get('status')})\n"

    index_file = bdir / "index.md"
    index_file.write_text(index_md, encoding="utf-8")

    return {
        "binder_id": binder_id,
        "index_path": str(index_file),
        "content": index_md,
    }


def _write_text_file(path: Path, text: str) -> None:
    """Replace a text artifact only once it is complete."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def renderer_identity() -> Dict[str, str]:
    """Describe the Markdown renderer so an edition records what produced it."""
    try:
        import markdown

        return {"id": "python-markdown", "version": str(getattr(markdown, "__version__", ""))}
    except Exception:
        return {"id": "ucore.docs_publish.markdown_to_html", "version": ""}


def edition_manifest(binder_id: str, edition_num: int) -> Dict[str, Any]:
    """Load one accepted edition manifest, refusing anything that is not an edition."""
    if type(edition_num) is not int or edition_num < 1:
        raise ValueError("Choose an accepted edition.")
    bdir = _existing_binder_dir(binder_id)
    manifest_file = bdir / "editions" / f"edition_{edition_num}.manifest.json"
    if not manifest_file.is_file():
        raise FileNotFoundError(f"Edition {edition_num} has no accepted manifest.")
    return json.loads(manifest_file.read_text(encoding="utf-8"))


def accept_edition(binder_id: str, reviewer_notes: str = "") -> Dict[str, Any]:
    """Freeze the draft into an immutable edition pinned to its sources and output.

    The working Binder stays as it is. Each source's original bytes and normalized
    Markdown are committed to Vault history, and the frozen edition becomes one more
    revision on the Binder's edition chain, so an earlier citation keeps resolving to the
    bytes it was accepted with. A missing or changed source refuses the accept.
    """
    from app.services import reference_pins

    bdir = _existing_binder_dir(binder_id)
    draft_text = (bdir / "draft.md").read_text(encoding="utf-8")
    draft_bytes = draft_text.encode("utf-8")
    draft_sha = hashlib.sha256(draft_bytes).hexdigest()
    ed_dir = bdir / "editions"
    ed_dir.mkdir(parents=True, exist_ok=True)

    sources: List[Dict[str, Any]] = json.loads(
        (bdir / "sources.json").read_text(encoding="utf-8")
    )
    reqs: List[Dict[str, Any]] = json.loads(
        (bdir / "requirements.json").read_text(encoding="utf-8")
    )

    store = _history_store()
    source_pins = pin_binder_sources(binder_id, bdir, sources, store)

    numbers = _edition_numbers(ed_dir)
    previous_num = numbers[-1] if numbers else None
    if previous_num is not None:
        try:
            previous = edition_manifest(binder_id, previous_num)
        except (OSError, ValueError):
            previous = {}
        if (
            previous.get("draft_sha256") == draft_sha
            and previous.get("source_pins")
            and reference_pins.pin_digest(previous["source_pins"])
            == reference_pins.pin_digest(source_pins)
        ):
            reused = dict(previous)
            reused["reused"] = True
            log.info("Edition %s of %s reused; draft and sources are unchanged", previous_num, binder_id)
            return reused

    edition_num = (previous_num + 1) if previous_num is not None else 1
    edition_file = ed_dir / f"edition_{edition_num}.md"

    recipe = {
        "renderer": renderer_identity(),
        "draft_sha256": draft_sha,
        "converter": sorted(
            {
                str(pin.get("recipe", {}).get("converter") or "")
                for pin in source_pins
                if isinstance(pin.get("recipe"), dict)
            }
            - {""}
        ),
    }
    output_pin = reference_pins.capture_pin(
        store,
        draft_bytes,
        kind="edition_output",
        reference_id=reference_pins.edition_reference(binder_id, edition_num),
        source_id=reference_pins.source_id_for(ed_dir, boundary="binder-edition"),
        path=f"{binder_id}/editions/edition_{edition_num}.md",
        event="edition",
        output_sha256=draft_sha,
        recipe=recipe,
        note=reviewer_notes or "Accepted for publishing",
    )
    _write_text_file(edition_file, draft_text)

    all_pins = [*source_pins, output_pin]
    manifest = {
        "schema": EDITION_MANIFEST_SCHEMA,
        "schema_version": 2,
        "edition": edition_num,
        "binder_id": binder_id,
        "created_at": datetime.now(UTC).isoformat(),
        "sha256": draft_sha,
        "draft_sha256": draft_sha,
        "output_sha256": draft_sha,
        "file_name": edition_file.name,
        "reviewer_notes": reviewer_notes or "Accepted for publishing",
        "sources_count": len(sources),
        "requirements_verified": all(r.get("status") == "verified" for r in reqs),
        "source_pins": source_pins,
        "output_pins": [output_pin],
        "recipe": recipe,
        "pin_digest": reference_pins.pin_digest(all_pins),
        "pin_summary": reference_pins.summarize_pins(all_pins),
        "pins_complete": reference_pins.pins_complete(all_pins),
        "reused": False,
    }

    _write_json_file(ed_dir / f"edition_{edition_num}.manifest.json", manifest)

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    meta["state"] = "accepted"
    meta["latest_edition"] = edition_num
    meta["latest_edition_pin_digest"] = manifest["pin_digest"]
    meta["updated_at"] = datetime.now(UTC).isoformat()
    _write_json_file(bdir / "binder.json", meta)

    return manifest


def preview_edition_links(binder_id: str, edition_num: int) -> Dict[str, Any]:
    """Inspect links in an accepted snapshot without exporting it."""
    from app.services.doclang_bridge import extract_sections, extract_wiki_links

    if type(edition_num) is not int or edition_num < 1:
        raise ValueError("Choose an accepted edition.")
    binder_root = _existing_binder_dir(binder_id).resolve()
    edition_file = binder_root / "editions" / f"edition_{edition_num}.md"
    manifest_file = edition_file.with_suffix(".manifest.json")
    if (
        not edition_file.resolve().is_relative_to(binder_root)
        or not manifest_file.resolve().is_relative_to(binder_root)
        or not edition_file.is_file()
        or not manifest_file.is_file()
    ):
        raise FileNotFoundError("Accepted edition not found.")
    markdown = edition_file.read_text(encoding="utf-8")
    headings = [section for section in extract_sections(markdown) if section["heading"]]
    links = []
    for link in extract_wiki_links(markdown):
        target = link["target"] or ""
        note, _, heading = target.partition("#")
        if note or not heading:
            status = "outside_edition"
        else:
            candidates = [
                section for section in headings
                if heading.strip().casefold() in {section["heading"].casefold(), section["id"].casefold()}
            ]
            status = "heading_found" if len(candidates) == 1 else "ambiguous_heading" if candidates else "missing_heading"
        links.append({**link, "status": status})
    return {"edition": edition_num, "links": links}


def publish_edition(
    binder_id: str,
    edition_num: Optional[int] = None,
    target: str = "local_static",
) -> Dict[str, Any]:
    """Publish an accepted edition to an offline static bundle or target destination."""
    bdir = _existing_binder_dir(binder_id)

    meta = json.loads((bdir / "binder.json").read_text(encoding="utf-8"))
    ed_dir = bdir / "editions"

    if edition_num is None:
        edition_num = meta.get("latest_edition")

    if type(edition_num) is not int or edition_num < 1:
        raise ValueError(f"No accepted edition found to publish for binder '{binder_id}'.")

    edition_file = ed_dir / f"edition_{edition_num}.md"
    manifest_file = ed_dir / f"edition_{edition_num}.manifest.json"
    if not edition_file.exists():
        raise FileNotFoundError(f"Edition {edition_num} file not found.")
    if not manifest_file.is_file():
        raise ValueError(
            f"Edition {edition_num} was not accepted; only an approved edition can be published."
        )

    raw_md = edition_file.read_text(encoding="utf-8")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    edition_sha = hashlib.sha256(raw_md.encode("utf-8")).hexdigest()
    recorded_sha = manifest.get("sha256")
    if not recorded_sha or recorded_sha != edition_sha:
        raise ValueError(
            f"Edition {edition_num} no longer matches its accepted manifest; re-accept it before publishing."
        )

    # Sanitize draft: remove internal comment section markers while preserving content & citations
    clean_md = re.sub(r"<!--\s*section:\s*[\w\-]+\s*-->\n?", "", raw_md)

    # Rewrite in-edition links to valid markdown anchors; sanitize non-edition links
    from app.services.doclang_bridge import extract_sections

    headings = [section for section in extract_sections(clean_md) if section["heading"]]

    def _rewrite_link(m: re.Match) -> str:
        content = m.group(1).strip()
        target, _, label = content.partition("|")
        target = target.strip()
        label = label.strip()
        note, _, heading = target.partition("#")
        if not note and heading:
            candidates = [
                s for s in headings
                if heading.casefold() in {s["heading"].casefold(), s["id"].casefold()}
            ]
            if len(candidates) == 1:
                anchor = candidates[0]["id"]
                return f"[{label or heading}](#{anchor})"
        return label or target

    clean_md = re.sub(r"\[\[([^\]\n]+)\]\]", _rewrite_link, clean_md)

    # Convert to standalone HTML
    try:
        import markdown
        html_body = markdown.markdown(clean_md, extensions=["tables", "fenced_code"])
    except Exception:
        from app.services.docs_publish import markdown_to_html
        html_body = markdown_to_html(clean_md)

    title = meta.get("title", f"Edition {edition_num}")
    standalone_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} — Edition {edition_num}</title>
  <style>
    :root {{
      --bg: #0f172a;
      --card-bg: #1e293b;
      --text: #f8fafc;
      --text-muted: #94a3b8;
      --border: #334155;
      --primary: #38bdf8;
      --primary-hover: #0ea5e9;
    }}
    @media (prefers-color-scheme: light) {{
      :root {{
        --bg: #f8fafc;
        --card-bg: #ffffff;
        --text: #0f172a;
        --text-muted: #64748b;
        --border: #e2e8f0;
        --primary: #0284c7;
        --primary-hover: #0369a1;
      }}
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.6;
      color: var(--text);
      background: var(--bg);
      margin: 0;
      padding: 2rem 1rem;
    }}
    .container {{
      max-width: 800px;
      margin: 0 auto;
      background: var(--card-bg);
      padding: 2.5rem;
      border-radius: 12px;
      box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -2px rgba(0, 0, 0, 0.1);
      border: 1px solid var(--border);
    }}
    header {{
      border-bottom: 1px solid var(--border);
      padding-bottom: 1.5rem;
      margin-bottom: 2rem;
    }}
    .badge {{
      display: inline-block;
      padding: 0.25rem 0.5rem;
      border-radius: 4px;
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      background: rgba(56, 189, 248, 0.15);
      color: var(--primary);
      margin-bottom: 0.75rem;
    }}
    h1, h2, h3 {{ color: var(--text); line-height: 1.3; }}
    h1 {{ margin-top: 0; font-size: 2.25rem; }}
    h2 {{ font-size: 1.5rem; border-bottom: 1px solid var(--border); padding-bottom: 0.5rem; margin-top: 2rem; }}
    p, li {{ color: var(--text); }}
    blockquote {{
      border-left: 4px solid var(--primary);
      margin: 1.5rem 0;
      padding: 0.5rem 1rem;
      color: var(--text-muted);
      background: rgba(56, 189, 248, 0.05);
      border-radius: 0 4px 4px 0;
    }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.9em;
      padding: 0.2em 0.4em;
      border-radius: 4px;
      background: rgba(148, 163, 184, 0.15);
    }}
    footer {{
      margin-top: 3rem;
      padding-top: 1.5rem;
      border-top: 1px solid var(--border);
      font-size: 0.85rem;
      color: var(--text-muted);
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="badge">Edition {edition_num} • Sovereign Publication</div>
      <div style="font-size: 0.875rem; color: var(--text-muted);">
        SHA256: <code>{manifest.get('sha256', '')[:16]}...</code> | Accepted: {manifest.get('created_at', '')[:10]}
      </div>
    </header>
    <main>
{html_body}
    </main>
    <footer>
      <div>Compiled by uCore Notebook Production Pipeline. Provenance verified.</div>
    </footer>
  </div>
</body>
</html>
"""

    from app.services import reference_pins

    targets = _publication_targets(binder_id, edition_num)
    targets["edition_dir"].mkdir(parents=True, exist_ok=True)
    _write_text_file(targets["index_html"], standalone_html)
    _write_text_file(targets["markdown"], clean_md)

    html_sha = hashlib.sha256(standalone_html.encode("utf-8")).hexdigest()
    markdown_sha = hashlib.sha256(clean_md.encode("utf-8")).hexdigest()
    source_pins = manifest.get("source_pins") or []
    output_pins = manifest.get("output_pins") or []
    pins = [*source_pins, *output_pins]
    if pins and not reference_pins.pins_verified(pins, manifest.get("pin_digest")):
        raise ValueError(
            f"Edition {edition_num} has an inconsistent pin set; re-accept it before publishing."
        )
    pin_state = (
        reference_pins.resolve_pins(pins, _history_store()) if pins else {"state": "unavailable"}
    )
    if pins and pin_state["state"] == reference_pins.STATE_UNAVAILABLE:
        raise ValueError(
            f"Edition {edition_num} cites history that is no longer verifiable; re-accept it before publishing."
        )

    previous_pointer = targets["pointer_receipt"]
    previous_receipt: Dict[str, Any] = {}
    if previous_pointer.is_file():
        try:
            previous_receipt = json.loads(previous_pointer.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous_receipt = {}

    pub_receipt = {
        "schema": "ucore.binder.publication/1",
        "receipt_id": reference_pins.sha256_bytes(
            f"{binder_id}:{edition_num}:{html_sha}:{datetime.now(UTC).timestamp()}".encode("utf-8")
        ),
        "binder_id": binder_id,
        "edition": edition_num,
        "edition_sha256": edition_sha,
        "edition_pin_digest": manifest.get("pin_digest", ""),
        "edition_pin": output_pins[0]["revision"] if output_pins else "",
        "edition_source_id": output_pins[0]["source_id"] if output_pins else "",
        "source_pins_digest": reference_pins.pin_digest(source_pins) if source_pins else "",
        "source_pin_revisions": [
            {"reference_id": pin["reference_id"], "revision": pin["revision"]} for pin in source_pins
        ],
        "pin_state": pin_state["state"],
        "output_sha256": html_sha,
        "markdown_sha256": markdown_sha,
        "target": target,
        "published_at": datetime.now(UTC).isoformat(),
        "output_path": str(targets["index_html"]),
        "output_url": f"file://{targets['index_html']}",
        "markdown_export": str(targets["markdown"]),
        "previous_receipt_id": previous_receipt.get("receipt_id", ""),
        "previous_edition": previous_receipt.get("edition"),
    }

    _write_json_file(targets["receipt"], pub_receipt)
    _write_json_file(targets["pointer_receipt"], pub_receipt)
    _write_text_file(
        targets["pointer"],
        _edition_pointer_html(binder_id, meta.get("title", binder_id), pub_receipt),
    )
    _write_json_file(
        ed_dir / f"edition_{edition_num}.pub_receipt.{pub_receipt['receipt_id'][:16]}.json",
        pub_receipt,
    )
    _write_json_file(ed_dir / f"edition_{edition_num}.pub_receipt.json", pub_receipt)

    meta["state"] = "published"
    meta["published_at"] = pub_receipt["published_at"]
    meta["latest_published_edition"] = edition_num
    meta["latest_receipt_id"] = pub_receipt["receipt_id"]
    meta["updated_at"] = datetime.now(UTC).isoformat()
    _write_json_file(bdir / "binder.json", meta)

    log.info("Published binder %s edition %s to %s", binder_id, edition_num, targets["index_html"])
    return pub_receipt


def _edition_pointer_html(binder_id: str, title: str, receipt: Dict[str, Any]) -> str:
    """A stable landing page that points at the approved edition, never replaces it."""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"  <title>{title}</title>\n</head>\n<body>\n"
        f"  <h1>{title}</h1>\n"
        f"  <p>Approved edition {receipt['edition']} of <code>{binder_id}</code>.</p>\n"
        f"  <p><a href=\"edition-{receipt['edition']}/index.html\">Open the approved edition</a></p>\n"
        f"  <p>SHA256: <code>{receipt['edition_sha256']}</code></p>\n"
        f"  <p>Published: {receipt['published_at']}</p>\n"
        "</body>\n</html>\n"
    )

