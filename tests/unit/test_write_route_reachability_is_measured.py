# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_write_route_reachability_is_measured.py
=======================================================
The count of write routes no screen can reach is a measurement now, not a claim.

For several stretches this audit quoted a number — "N write routes have no front-end
reference" — that nothing in the tree produced. A number no measurement produces is
a rumour, and this repository has already been bitten once by exactly that: F-77's
findings index row said "26 controls" while its own test file said 29.

The measurement is `audit-2026-10/write_route_reachability.py`. These controls pin
the four things that make it trustworthy:

* **It reads the app that ships.** Routes come from the assembled application, so a
  router module that is never mounted contributes nothing to the denominator.
* **It can say no.** A fabricated path resolves to nothing, and a route the front
  end demonstrably calls resolves to a call site — asserted against a path the
  client's own API layer posts to, not against a description of one.
* **A mention is not a call.** A path appearing only in a comment is its own bucket,
  so a documented route cannot inflate "somebody calls this".
* **Its rules do not hide gaps.** Every headless-by-rule row carries its reason, and
  the rule list is asserted not to contain the route family this tool once swallowed
  (`/auth/2fa/*` — enrolment with no screen, which a broad "auth is the client's job"
  rule had classified away).

The committed artifact's totals are compared against a live run, because a figure in
a document that no longer matches its own tool is the defect this file exists for.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "audit-2026-10" / "write_route_reachability.py"
ARTIFACT = ROOT / "audit-2026-10" / "source" / "write-route-reachability.json"


def _tool():
    """The measurement module, loaded from its file (it lives outside a package)."""
    spec = importlib.util.spec_from_file_location("write_route_reachability", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["write_route_reachability"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def measurement():
    module = _tool()
    routes = module.assembled_routes()
    sources = [(path, path.read_text(encoding="utf-8", errors="replace")) for path in module.frontend_sources()]
    return module, routes, sources, module.classify(routes, sources)


def test_the_measurement_reads_the_app_and_the_front_end_tree(measurement):
    _module, routes, sources, _report = measurement
    assert len(routes) > 300, f"only {len(routes)} write routes found — is the app being assembled?"
    assert len(sources) >= 100, (
        f"only {len(sources)} front-end sources read — the scan would call everything unreferenced"
    )
    # the denominator is the app's own, not a list compiled by hand
    assert all(method in ("POST", "PUT", "PATCH", "DELETE") for method, _path, _where in routes)


def test_the_buckets_account_for_every_route(measurement):
    _module, routes, _sources, report = measurement
    total = (
        report["called_from_the_frontend"]
        + report["mentioned_but_never_called"]
        + report["headless_by_rule"]
        + report["unreferenced_anywhere"]
    )
    assert total == report["write_routes_total"] == len(routes), (
        "the buckets must account for every route in the denominator — a route that is in none of "
        "them is a route the reader cannot see"
    )


def test_it_can_find_a_call_site_and_can_say_no(measurement):
    module, routes, sources, _report = measurement
    # A route the client's own API layer posts to (`frontend/src/hooks/useApi.ts`,
    # `features/chart-bot/services/chart-api.ts`). If this stops resolving, the matcher
    # is broken rather than the app having changed — which is why it is asserted here.
    known = "/api/v1/trading/orders"
    assert known in {path for _method, path, _where in routes}
    found = module.find_reference(module.path_pattern(known), sources)
    assert found is not None, f"{known} has no reference in the front end, but the client posts to it"
    assert found[1] == "call", f"{known} resolved as a {found[1]}, not a call site: {found[0]}"

    # and the negative: a fabricated path must resolve to nothing
    fabricated = module.find_reference(module.path_pattern("/api/v1/nothing/calls/this/9f3c1a77"), sources)
    assert fabricated is None, f"the matcher 'found' a fabricated path at {fabricated} — it matches more than paths"


def test_a_comment_is_not_a_call_site(tmp_path):
    """The distinction the buckets exist for, on input built for the purpose.

    The first version of this control iterated the live report's mention rows — and
    when the injector made every reference a "call", that list was empty and the
    loop body never ran: the control passed in exactly the case it existed to
    catch. So the property is now exercised against two synthetic sources, one a
    comment and one a call, and the live report is asserted to still contain
    mentions as a separate, non-vacuous fact.
    """
    module = _tool()
    route = "/api/v1/trading/orders/{order_id}/cancel"
    pattern = module.path_pattern(route)

    comment = tmp_path / "comment.ts"
    comment.write_text("// POST /api/v1/trading/orders/{order_id}/cancel\n")
    called = tmp_path / "call.ts"
    called.write_text("await api.post(`/trading/orders/${orderId}/cancel`);\n")

    mentioned = module.find_reference(pattern, [(comment, comment.read_text())])
    assert mentioned is not None, "a comment naming the route must still be found"
    assert mentioned[1] == "mention", f"a comment was counted as a {mentioned[1]}"

    resolved = module.find_reference(pattern, [(called, called.read_text())])
    assert resolved is not None, "a call site must be found"
    assert resolved[1] == "call", f"a call site was counted as a {resolved[1]}"

    # and a call site wins over an earlier mention anywhere in the scan
    both = module.find_reference(pattern, [(comment, comment.read_text()), (called, called.read_text())])
    assert both is not None and both[1] == "call", both


def test_a_call_to_a_longer_path_is_not_a_call_to_its_prefix(tmp_path):
    """The defect this matcher had, on input built for the purpose.

    Found while measuring F-84: the page that calls
    `/superadmin/trading/interventions/{id}/execute` was counted as calling
    `/superadmin/trading/interventions` as well, so one call site was credited to
    two routes and "called from the front end" read higher than the evidence
    supported. Two false positives were already in the committed artifact
    (`/superadmin/rate-limits` and `/trading/order`, both matched inside longer
    paths). An instrument whose error direction is to *overstate* coverage is the
    one an audit can least afford to trust, so the boundary is asserted here in
    both directions: a longer path must not satisfy a shorter route, and the
    shorter route written on its own still must.
    """
    module = _tool()
    parent = module.path_pattern("/api/v1/superadmin/rate-limits")

    longer = tmp_path / "longer.ts"
    longer.write_text("await api.post(`/superadmin/rate-limits/${windowId}/reset`);\n")
    assert module.find_reference(parent, [(longer, longer.read_text())]) is None, (
        "a call to a longer path was counted as a call to its prefix"
    )

    hyphenated = tmp_path / "hyphenated.ts"
    hyphenated.write_text("await api.post('/superadmin/rate-limits-archive');\n")
    assert module.find_reference(parent, [(hyphenated, hyphenated.read_text())]) is None, (
        "a call to a hyphenated sibling was counted as a call to this route"
    )

    itself = tmp_path / "itself.ts"
    itself.write_text("await api.post('/superadmin/rate-limits', { window: '1h' });\n")
    resolved = module.find_reference(parent, [(itself, itself.read_text())])
    assert resolved is not None and resolved[1] == "call", resolved

    with_query = tmp_path / "query.ts"
    with_query.write_text("await api.post(`/superadmin/rate-limits?dry_run=1`);\n")
    resolved = module.find_reference(parent, [(with_query, with_query.read_text())])
    assert resolved is not None and resolved[1] == "call", resolved


def test_the_live_scan_reports_mentions_at_all(measurement):
    """A non-empty-membership assertion, so the bucket cannot be silently empty.

    With this many write routes and this much documentation in the front end, a
    scan that found no mention-only route would be broken rather than lucky — and
    an empty bucket is what makes a per-row loop vacuous.
    """
    _module, _routes, _sources, report = measurement
    assert report["mentioned_but_never_called"] > 0, (
        "no mention-only routes were found in a front end that documents endpoints in comments — "
        "the mention bucket is empty, and any per-row control over it proves nothing"
    )
    for row in report["mentioned_but_never_called_detail"]:
        assert row["mention"], row


def test_headless_routes_are_named_with_their_reason(measurement):
    _module, _routes, _sources, report = measurement
    for row in report["headless_by_rule_detail"]:
        assert row["rule"], f"{row['path']} is classified headless with no stated reason"
    reasons = {row["rule"] for row in report["headless_by_rule_detail"]}
    for reason in reasons:
        assert reason.startswith(
            (
                "inbound provider webhook",
                "credential entry point",
                "liveness probe",
                "scrape endpoint",
                "API documentation",
                "schema mount",
                "infrastructure mount",
                "internal surface",
                "scheduled job",
                "job runner control",
                "websocket",
            )
        ), reason


def test_the_rules_do_not_swallow_the_two_factor_enrolment_gap(measurement):
    """A regression control for a mistake this tool actually made.

    The first version of the rule list classified every `/auth/...` route as "called by
    the client's auth layer". `/auth/2fa/setup`, `/auth/2fa/confirm` and `/auth/2fa/disable`
    have no call site anywhere in the front end, so the rule turned a real gap — the
    platform offers TOTP enrolment and no screen enrols anyone — into a named non-issue.
    The fix was to narrow the rule, and this asserts it stays narrow.
    """
    module, _routes, _sources, report = measurement
    two_factor = {
        row["path"] for bucket in ("headless_by_rule_detail",) for row in report[bucket] if "/2fa/" in row["path"]
    }
    assert not two_factor, f"the rule list is hiding the 2FA enrolment gap again: {sorted(two_factor)}"
    reported = {
        row["path"]
        for bucket in ("mentioned_but_never_called_detail", "unreferenced_detail")
        for row in report[bucket]
        if "/2fa/" in row["path"]
    }
    assert reported, "the 2FA enrolment routes disappeared from the findings — the tool stopped looking"


def test_the_committed_artifact_matches_a_live_run(measurement):
    """A figure in a document that no longer matches its tool is the defect itself."""
    _module, _routes, _sources, report = measurement
    assert ARTIFACT.exists(), "the measurement artifact ships with the tool"
    committed = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    keys = (
        "write_routes_total",
        "called_from_the_frontend",
        "mentioned_but_never_called",
        "headless_by_rule",
        "unreferenced_anywhere",
    )
    stale = [
        f"{key}: the committed artifact says {committed[key]} and a live run says {report[key]}"
        for key in keys
        if committed[key] != report[key]
    ]
    # The tool needs the assembled app, which a workstation without the web stack cannot build, so
    # the live report is printed whole: what `--write` would have written is then in the CI log.
    assert not stale, (
        "; ".join(stale)
        + f" — re-run `python {TOOL.relative_to(ROOT)} --write`. The live report that run would write:\n"
        + "BEGIN-WRITE-ROUTE-REPORT\n"
        + json.dumps(report, indent=2)
        + "\nEND-WRITE-ROUTE-REPORT"
    )


def test_the_self_test_passes_and_notices_a_broken_scan():
    """`--self-test` is the tool's own control; here it is asserted to be one."""
    proc = subprocess.run(
        [sys.executable, str(TOOL), "--self-test"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=900,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert "call site" in proc.stdout, proc.stdout[-500:]
