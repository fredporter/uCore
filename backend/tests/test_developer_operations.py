from __future__ import annotations

import json

import pytest

from app.services.developer_operations import DeveloperOperationManager


def test_developer_operations_are_retired(tmp_path):
    manager = DeveloperOperationManager(tmp_path / "operations.json")

    capabilities = manager.capabilities()
    assert capabilities["available"] is False
    assert capabilities["status"] == "retired"
    assert capabilities["actions"] == []

    with pytest.raises(PermissionError, match="retired"):
        manager.create(action="review-working-tree", repository="uCore", prompt="Review", context={})
    with pytest.raises(PermissionError, match="retired"):
        manager.approve("missing")
    with pytest.raises(PermissionError, match="retired"):
        manager.apply_proposal("missing", "README.md", "fingerprint")


def test_historical_operations_remain_readable_and_cancellable(tmp_path):
    path = tmp_path / "operations.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "historical",
                    "action": "review-working-tree",
                    "repository": "uCore",
                    "prompt": "Review",
                    "context": {},
                    "writeCapable": False,
                    "status": "running",
                    "createdAt": 1,
                    "updatedAt": 1,
                    "events": [],
                }
            ]
        ),
        encoding="utf-8",
    )

    manager = DeveloperOperationManager(path)
    operation = manager.get("historical")
    assert operation.status == "interrupted"
    assert manager.list() == [operation.public()]


@pytest.mark.asyncio
async def test_historical_operation_can_be_cancelled(tmp_path):
    path = tmp_path / "operations.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "historical",
                    "action": "review-working-tree",
                    "repository": "uCore",
                    "prompt": "Review",
                    "context": {},
                    "writeCapable": False,
                    "status": "awaiting_approval",
                    "createdAt": 1,
                    "updatedAt": 1,
                    "events": [],
                }
            ]
        ),
        encoding="utf-8",
    )

    manager = DeveloperOperationManager(path)
    operation = await manager.cancel("historical")
    assert operation.status == "cancelled"
