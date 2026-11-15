from __future__ import annotations

from core.ai_tool_permissions import (
    ToolPermission,
    ToolPermissionRegistry,
    ToolRisk,
)
from persistence.approval_store import DurableApprovalStore


def _registry(tmp_path) -> ToolPermissionRegistry:
    return ToolPermissionRegistry(
        [
            ToolPermission("market.read", "1.0.0", ToolRisk.READ_ONLY),
            ToolPermission("paper.order", "1.0.0", ToolRisk.PAPER_TRADING),
            ToolPermission("live.order", "1.0.0", ToolRisk.LIVE_TRADING),
            ToolPermission("account.close", "1.0.0", ToolRisk.IRREVERSIBLE),
        ],
        version="permissions-2026-09-05",
        approval_store=DurableApprovalStore(tmp_path / "approvals.sqlite3"),
    )


def test_unknown_tools_fail_closed(tmp_path) -> None:
    review = _registry(tmp_path).review("unknown")

    assert review.allowed is False
    assert review.reason_codes == ("tool_not_registered",)


def test_only_reading_runs_free(tmp_path) -> None:
    """Owner decision 2026-11-04 (BOPS row 14): reads run free, writes ask.

    A paper order used to be allowed with no approval, because only `live_trading`
    and `irreversible` risk were in the set. Paper money is still state a person
    did not ask to move, so the rule is the tier: anything above `READ_ONLY` needs
    a durable approval bound to the exact invocation.
    """
    registry = _registry(tmp_path)

    assert registry.review("market.read").allowed is True
    assert registry.review("paper.order").allowed is False
    assert registry.review("paper.order").reason_codes == ("human_approval_required",)


def test_a_paper_tool_runs_with_a_bound_approval(tmp_path) -> None:
    registry = _registry(tmp_path)
    parameters = {"symbol": "EURUSD", "qty": 1}
    approval = registry.issue_approval(
        "paper.order", parameters=parameters, requester="operator-1", scope="account:paper"
    )

    assert (
        registry.review(
            "paper.order",
            approved=approval,
            parameters=parameters,
            requester="operator-1",
            scope="account:paper",
        ).allowed
        is True
    )


def test_an_unregistered_read_tool_still_needs_a_registration(tmp_path) -> None:
    """The tier rule must not become a path around registration."""
    review = _registry(tmp_path).review("some.other.read")
    assert review.allowed is False
    assert review.reason_codes == ("tool_not_registered",)


def test_live_trading_requires_approval_and_live_mode(tmp_path) -> None:
    registry = _registry(tmp_path)
    parameters = {}
    approval = registry.issue_approval(
        "live.order", parameters=parameters, requester="operator-1", scope="account:paper"
    )

    assert registry.review("live.order").reason_codes == ("human_approval_required",)
    common = {
        "approved": approval,
        "parameters": parameters,
        "requester": "operator-1",
        "scope": "account:paper",
    }
    assert registry.review("live.order", **common).reason_codes == ("live_tool_requires_live_mode",)
    assert registry.review("live.order", live_mode=True, **common).allowed is True


def test_irreversible_tools_require_approval(tmp_path) -> None:
    review = _registry(tmp_path).review("account.close")

    assert review.allowed is False
    assert review.reason_codes == ("human_approval_required",)


def test_requires_approval_is_enforced_for_paper_tools(tmp_path) -> None:
    registry = ToolPermissionRegistry(
        [ToolPermission("paper.review", "1.0.0", ToolRisk.PAPER_TRADING, requires_approval=True)],
        version="permissions-test",
        approval_store=DurableApprovalStore(tmp_path / "paper-approvals.sqlite3"),
    )

    assert registry.review("paper.review").reason_codes == ("human_approval_required",)
    parameters = {"review_id": "review-1"}
    approval = registry.issue_approval(
        "paper.review", parameters=parameters, requester="operator-1", scope="account:paper"
    )
    assert (
        registry.review(
            "paper.review",
            approved=approval,
            parameters=parameters,
            requester="operator-1",
            scope="account:paper",
        ).allowed
        is True
    )


def test_duplicate_permission_names_fail_closed() -> None:
    permissions = [
        ToolPermission("same.tool", "1.0.0", ToolRisk.READ_ONLY),
        ToolPermission("same.tool", "2.0.0", ToolRisk.PAPER_TRADING),
    ]

    try:
        ToolPermissionRegistry(permissions, version="permissions-test")
    except ValueError as exc:
        assert "duplicate tool permission" in str(exc)
    else:
        raise AssertionError("duplicate registrations must not silently overwrite one another")
