# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Regression tests for S-57 — the affiliate payout task pays a manager that
is always empty.

The Celery task `celery_app.affiliate_commission_payout` previously:

1. Constructed a fresh ``AffiliateManager()`` instead of using the module-level
   singleton. The singleton is wired with a session factory by
   ``init_affiliate_manager`` at startup; a fresh instance has none, so its
   working set is empty on every run and nothing is ever paid.
2. Called ``mgr.process_pending_payouts()``, a method that did not exist on
   ``AffiliateManager``, so the call raised ``AttributeError`` — swallowed by
   the task's exception handler, which logged and retried.

Both defects are fixed: the task uses ``affiliate_manager`` (the singleton)
and ``process_pending_payouts`` is implemented on ``AffiliateManager``.
"""

from __future__ import annotations

import inspect
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from monetization.affiliate import AffiliateManager, AffiliateStatus


pytestmark = pytest.mark.unit


class TestProcessPendingPayoutsExists:
    """The method the Celery task calls must exist on AffiliateManager."""

    def test_the_method_is_defined(self):
        assert callable(
            getattr(AffiliateManager, "process_pending_payouts", None)
        ), "process_pending_payouts must exist — the Celery task calls it"

    def test_the_task_imports_the_singleton(self):
        """The task must use the wired singleton, not construct a fresh one."""
        import ast
        from pathlib import Path

        tree = ast.parse(Path("celery_app.py").read_text())
        # Find the affiliate_commission_payout function.
        func = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "affiliate_commission_payout":
                func = node
                break
        assert func is not None, "affiliate_commission_payout must exist"

        # The function must contain an `ImportFrom` of `affiliate_manager`.
        has_singleton_import = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "monetization.affiliate"
            and any(a.name == "affiliate_manager" for a in node.names)
            for node in ast.walk(func)
        )
        assert has_singleton_import, (
            "the task must import the module-level singleton, which is wired "
            "with a session factory at startup; a fresh AffiliateManager() "
            "has an empty working set and pays nothing (S-57)"
        )

        # The function must NOT contain a `Call` to `AffiliateManager(...)`.
        has_fresh_construct = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "AffiliateManager"
            for node in ast.walk(func)
        )
        assert not has_fresh_construct, (
            "the task must not construct a fresh AffiliateManager() — "
            "it has no session factory and starts empty"
        )


class TestProcessPendingPayoutsLogic:
    """The method must create payouts for eligible affiliates."""

    def test_no_affiliates_pays_nothing(self):
        mgr = AffiliateManager(session_factory=None)
        result = mgr.process_pending_payouts()
        assert result["paid_count"] == 0
        assert result["total_paid_usd"] == 0.0

    def test_affiliate_below_minimum_is_skipped(self):
        mgr = AffiliateManager(session_factory=None)
        mgr.create_affiliate(user_id="u1")
        mgr.approve_affiliate(mgr.get_user_affiliate("u1").affiliate_id)

        # No referrals = no commissions = below MIN_PAYOUT
        result = mgr.process_pending_payouts()
        assert result["paid_count"] == 0

    def test_eligible_affiliate_gets_a_payout(self):
        mgr = AffiliateManager(session_factory=None)
        aff = mgr.create_affiliate(user_id="u2")
        mgr.approve_affiliate(aff.affiliate_id)

        # Create a referral and convert it to earn a commission above MIN_PAYOUT.
        mgr.create_referral(aff.code, "u_referred")
        from monetization.pricing import SubscriptionTier

        mgr.convert_referral("u_referred", SubscriptionTier.PROFESSIONAL, Decimal("2000.00"))

        result = mgr.process_pending_payouts()
        assert result["paid_count"] == 1, (
            "an active affiliate with outstanding commissions above MIN_PAYOUT "
            "must get a payout created"
        )
        assert result["total_paid_usd"] > 0.0

    def test_non_active_affiliates_are_skipped(self):
        mgr = AffiliateManager(session_factory=None)
        aff = mgr.create_affiliate(user_id="u3")
        # Do NOT approve — affiliate stays PENDING.
        mgr.create_referral(aff.code, "u_referred3")
        from monetization.pricing import SubscriptionTier

        mgr.convert_referral("u_referred3", SubscriptionTier.PROFESSIONAL, Decimal("2000.00"))

        result = mgr.process_pending_payouts()
        assert result["paid_count"] == 0, (
            "inactive (PENDING) affiliates must not receive payouts"
        )
