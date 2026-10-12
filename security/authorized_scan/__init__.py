# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Authorised security scan runner — defensive, staging-first, two-person.

Point read-only scanners at hosts this platform already owns, and track what
they find. Nothing here can be pointed at a host that is not registered, and
nothing here runs without two superadmins agreeing to it.

The guarantee rests on :mod:`.scope` (the target must be ours and must be
staging), :mod:`.approvals` (two different people, short-lived, single-use),
:mod:`.store` (a kill switch that survives restarts, and an audit log that
cannot be edited silently), and :mod:`.checks` (read-only probes under a hard
budget, with an uncompleted check reported as ``unmeasured`` rather than as a
clean pass).

Quick start::

    from security.authorized_scan import ScanStore, approvals, runner, scope

    store = ScanStore()
    store.set_targets([{"host": "staging.example.com", "environment": "staging"}])

    request = approvals.request_approval(store, host="staging.example.com",
                                         checks=["tls_configuration"], requester="alice")
    approvals.approve(store, request["id"], "bob")          # a different person
    report = runner.run_scan(store, approval_id=request["id"], actor="bob")

The HTTP surface is ``security.authorized_scan.api``, mounted from
``api/server.py`` under ``/api/superadmin/scans`` behind
``require_superadmin_2fa``. External scanners (nmap, ZAP baseline, testssl) stay
off unless the deployment sets ``SECURITY_SCAN_EXTERNAL_TOOLS``.
"""

from __future__ import annotations

from .anomalies import SymbolRejected, auth_bursts, detect, order_bursts, tick_spikes, validate_symbols
from .approvals import ApprovalError, approve, consume, pending, request_approval, revoke, usability
from .checks import Budget, CheckResult, Probe, ProbeStopped, available_checks
from .findings import fingerprint, merge_finding, new_finding, normalise_severity, summarise
from .runner import ScanRefused, run_scan
from .scope import ENV_ALLOW_PRODUCTION, ENV_STAGING_HOSTS, OutOfScopeError, assert_in_scope
from .store import ScanStore, atomic_write_json, read_json, state_dir

__all__ = [
    "ENV_ALLOW_PRODUCTION",
    "SymbolRejected",
    "ENV_STAGING_HOSTS",
    "ApprovalError",
    "Budget",
    "CheckResult",
    "OutOfScopeError",
    "Probe",
    "ProbeStopped",
    "ScanRefused",
    "ScanStore",
    "approve",
    "auth_bursts",
    "assert_in_scope",
    "atomic_write_json",
    "available_checks",
    "consume",
    "detect",
    "fingerprint",
    "merge_finding",
    "new_finding",
    "normalise_severity",
    "order_bursts",
    "pending",
    "read_json",
    "request_approval",
    "revoke",
    "run_scan",
    "state_dir",
    "summarise",
    "tick_spikes",
    "usability",
    "validate_symbols",
]
