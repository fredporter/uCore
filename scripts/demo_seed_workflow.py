"""Run the first-run Vault and scheduled Binder summary demo in disposable state."""

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory


async def run_demo(root: Path, provider: str, model: str) -> dict:
    # Set fixture paths before loading uCore settings or constructing any stores.
    runtime = root / "runtime"
    os.environ.update(
        UDOS_ROOT=str(root / "Code"),
        UDOS_HOME=str(runtime),
        UCORE_DATA_DIR=str(runtime / "data"),
        UCORE_CONFIG_DIR=str(runtime / "config"),
        UCORE_LOGS_DIR=str(runtime / "logs"),
        UCORE_MEMORY_DIR=str(runtime / "memory"),
        UCORE_SECRETS_DIR=str(runtime / "secrets"),
        UDOS_VAULT_ROOT=str(root / "Vault"),
        UDOS_SHARED_ROOT=str(root / "Shared"),
        UDOS_PUBLIC_ROOT=str(root / "Public"),
        UFLOW_TASKS_DIR=str(runtime / "flow" / "tasks"),
    )

    from app.api.user_workflow import (
        _seed_user_tasks,
        _seed_user_vault_docs,
        _seed_workflows,
    )
    from app.flow import binder_engine
    from app.flow.task_store import (
        default_tasker_dir,
        read_task_markdown,
        scan_tasker_boards,
    )
    from app.services import (
        assistant_profile,
        identity,
        intake_service,
        reference_catalogue,
    )
    from app.services.doclang_bridge import extract_frontmatter
    from app.services.maintenance_scheduler import MaintenanceScheduler
    from app.services.timing import Schedule, TimingStore, write_schedules
    from app.services.workflow_manager import WorkflowManager

    (runtime / "data").mkdir(parents=True)
    owner = identity.get_full_identity()["active_profile_id"]
    vault_seed = _seed_user_vault_docs()
    task_seed = _seed_user_tasks(runtime / "flow" / "tasks")
    workflow_seed = _seed_workflows()
    if provider == "ollama":
        assistant_profile.save_preferences(owner, {"chat_mode": "ollama", "model": model})

    binder_id = "seed-research-demo"
    binder_engine.create_binder(binder_id, "Seed research demo", "Summarise a pinned decision")
    binder = root / "Vault" / binder_id
    source = intake_service.intake_binder_source(
        binder_dir=binder,
        file_name="decision.md",
        doc_id="seed-decision",
        content_bytes=(
            b"# Review decision\n\nThe team agreed to review the draft on Friday. "
            b"The review is pending.\n"
        ),
    )
    binder_engine.attach_source_to_binder(
        binder_id,
        source["doc_id"],
        source["file_name"],
        source_sha256=source["source_sha256"],
        markdown_path=source["markdown_path"],
        original_path=source["original_path"],
    )
    edition = binder_engine.accept_edition(binder_id)
    manifest = binder / "editions" / f"edition_{edition['edition']}.manifest.json"
    reference_catalogue.refresh_binder_edition(manifest)
    pin = next(
        pin for pin in edition["source_pins"] if pin["reference_id"].endswith(":normalized")
    )
    working_source = binder / "sources" / source["doc_id"] / "document.md"
    working_source.write_text(
        "# Review decision\n\nThe team agreed to move the draft review to Monday. "
        "The review is pending.\n", encoding="utf-8",
    )

    manager = WorkflowManager()
    workflow_id = "wf-seed-binder-summary"
    manager.create_workflow(
        workflow_id,
        "Summarise the seed Binder decision",
        [{
            "type": "skill",
            "skill_id": "summarise_excerpt",
            "params": {"binder_id": binder_id, "source_id": pin["source_id"], "provider": provider},
        }],
        owner=owner,
    )
    timing = TimingStore()
    receipts = []
    for revision, expected in ((1, "review_pending"), (2, "unchanged"), (3, "review_pending")):
        if revision == 3:
            edition = binder_engine.accept_edition(binder_id)
            manifest = binder / "editions" / f"edition_{edition['edition']}.manifest.json"
            reference_catalogue.refresh_binder_edition(manifest)
            pin = next(
                pin for pin in edition["source_pins"] if pin["reference_id"].endswith(":normalized")
            )
        schedule = Schedule(
            schedule_id="seed-binder-summary",
            workflow_id=workflow_id,
            owner=owner,
            kind="delay",
            delay_seconds=1,
            revision=revision,
        )
        write_schedules([schedule])
        timing.upsert_schedule(schedule)
        occurrence = timing.plan_delay(schedule, now=datetime.now(UTC) - timedelta(seconds=1))
        scheduler = MaintenanceScheduler(jobs=())
        await scheduler.start()
        try:
            async with asyncio.timeout(75):
                while True:
                    row = timing.get_occurrence(occurrence)
                    if row["status"] == "completed":
                        break
                    if row["status"] in {"skipped", "missed"}:
                        raise RuntimeError(f"Seed schedule {row['status']}: {row.get('reason')}")
                    await asyncio.sleep(0.2)
        finally:
            await scheduler.stop()
        run = manager.get_run(row["run_id"], owner=owner)
        result = run["steps"][0]["result"]
        if run["status"] != "completed" or result.get("status") != expected:
            raise RuntimeError(f"Expected {expected}: {result}")
        citation = result["sources"][0]
        if (citation["revision"], citation["payload_sha256"]) != (
            pin["revision"], pin["payload_sha256"]
        ):
            raise RuntimeError("The seed summary did not cite the accepted revision.")
        receipts.append({"run_id": run["run_id"], "occurrence_id": occurrence, **result})

    tasker_dir = default_tasker_dir()
    boards = []
    for board in scan_tasker_boards(tasker_dir)["boards"]:
        lanes = Counter()
        tasks = []
        for name in board["items"]:
            task = read_task_markdown(board=board["name"], task=name, tasker_dir=tasker_dir)
            fields, _ = extract_frontmatter(task["content"])
            lanes[fields["status"]] += 1
            tasks.append({
                "title": fields["task"],
                "status": fields["status"],
                "path": str(Path(task["path"]).relative_to(root)),
            })
        boards.append({
            "name": board["name"],
            "lanes": dict(lanes),
            "tasks": tasks,
        })

    return {
        "seed": {
            "vault_documents": vault_seed["created_count"],
            "tasks": task_seed["created_count"],
            "manual_workflows": workflow_seed["created_count"],
            "binder": binder_id,
            "edition": edition["edition"],
            "edition_manifests": [
                str(path.relative_to(root))
                for path in sorted((binder / "editions").glob("edition_*.manifest.json"))
            ],
            "summary_workflow_id": workflow_id,
            "kanban": boards,
        },
        "provider": provider,
        "receipts": receipts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("ollama", "apple_on_device"), default="ollama")
    parser.add_argument("--model", default="mistral:7b", help="Installed Ollama model for this demo")
    parser.add_argument("--keep", action="store_true", help="Keep the disposable demo for inspection")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="udos-seed-workflow-", delete=not args.keep) as directory:
        root = Path(directory).resolve()
        if args.keep:
            print(f"Seed demo directory: {root}", file=sys.stderr)
        result = asyncio.run(run_demo(root, args.provider, args.model))
        if args.keep:
            result["demo_directory"] = str(root)
            (root / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
