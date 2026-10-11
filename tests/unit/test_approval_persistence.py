from __future__ import annotations

import multiprocessing
import sqlite3
import time
from pathlib import Path

import pytest

from core.ai_tool_permissions import ApprovalRef, ToolPermission, ToolPermissionRegistry, ToolRisk
from persistence.approval_store import ApprovalStorageUnavailable, DurableApprovalStore


def _registry(path: Path, now: list[float] | None = None) -> ToolPermissionRegistry:
    clock = (lambda: now[0]) if now is not None else None
    store = DurableApprovalStore(path, clock=clock or time.time)
    kwargs = {"approval_store": store}
    if clock is not None:
        kwargs["clock"] = clock
    return ToolPermissionRegistry(
        [ToolPermission("live.order", "1.0.0", ToolRisk.LIVE_TRADING)],
        version="permissions-test",
        **kwargs,
    )


def _verify_after_restart(path_string: str, approval: ApprovalRef, result_queue: object) -> None:
    registry = _registry(Path(path_string))
    result = registry.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )
    result_queue.put(result)


def test_approval_survives_registry_restart(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    first = _registry(path)
    approval = first.issue_approval(
        "live.order",
        parameters={"symbol": "XAUUSD", "quantity": 1},
        requester="operator-1",
        scope="account:paper",
    )

    second = _registry(path)
    assert second.review(
        "live.order",
        approved=approval,
        parameters={"symbol": "XAUUSD", "quantity": 1},
        requester="operator-1",
        scope="account:paper",
        live_mode=True,
    ).allowed


def test_expired_approval_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    now = [100.0]
    registry = _registry(path, now)
    approval = registry.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
    )
    now[0] = approval.expires_at

    assert not registry.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )


def test_revocation_survives_registry_restart(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    first = _registry(path)
    approval = first.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
    )
    assert first.revoke_approval(approval.ref, revoked_by="superadmin")

    second = _registry(path)
    assert not second.verify_approval(
        "live.order",
        parameters={"symbol": "XAUUSD"},
        requester="operator-1",
        scope="account:paper",
        approval=approval,
    )


def test_approval_storage_is_bound_to_exact_request(tmp_path: Path) -> None:
    registry = _registry(tmp_path / "approvals.sqlite3")
    approval = registry.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD", "quantity": 1}, requester="operator-1", scope="account:paper"
    )
    for parameters, requester, scope in (
        ({"symbol": "XAUUSD", "quantity": 2}, "operator-1", "account:paper"),
        ({"symbol": "XAUUSD", "quantity": 1}, "operator-2", "account:paper"),
        ({"symbol": "XAUUSD", "quantity": 1}, "operator-1", "account:other"),
    ):
        assert not registry.verify_approval(
            "live.order", parameters=parameters, requester=requester, scope=scope, approval=approval
        )


def test_unavailable_storage_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "not_a_database"
    path.mkdir()
    registry = _registry(path)
    approval = ApprovalRef(
        ref="x",
        action="live.order",
        parameters_hash="0" * 64,
        requester="operator-1",
        scope="account:paper",
        binding_hash="0" * 64,
        expires_at=9999999999.0,
    )
    assert not registry.verify_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper", approval=approval
    )
    with pytest.raises(ApprovalStorageUnavailable):
        registry.issue_approval(
            "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
        )


def test_two_processes_can_read_the_same_record(tmp_path: Path) -> None:
    path = tmp_path / "approvals.sqlite3"
    first = _registry(path)
    approval = first.issue_approval(
        "live.order", parameters={"symbol": "XAUUSD"}, requester="operator-1", scope="account:paper"
    )
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue()
    process = context.Process(target=_verify_after_restart, args=(str(path), approval, result_queue))
    process.start()
    process.join(timeout=10)
    assert process.exitcode == 0
    assert result_queue.get(timeout=2) is True


def test_schema_contains_revocation_and_expiry_columns(tmp_path: Path) -> None:
    store = DurableApprovalStore(tmp_path / "approvals.sqlite3")
    store.issue(
        ref="ref",
        action="live.order",
        parameters_hash="0" * 64,
        requester="op",
        scope="s",
        binding_hash="1" * 64,
        expires_at=1000.0,
    )
    with sqlite3.connect(tmp_path / "approvals.sqlite3") as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(ai_approval_records)")}
    assert {"expires_at", "revoked_at", "revoked_by"} <= columns
