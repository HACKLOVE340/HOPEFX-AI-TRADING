#!/usr/bin/env python3
"""Build a truthful NOT-RUN worklist for the institutional frontend page tiers.

The route inventory is static analysis, not browser evidence. This generator
creates one explicit status row for each method required by the page's tier and
marks every unmeasured check NOT RUN; it never upgrades static/test evidence to
a runtime pass.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "docs/audit/plans/2026-12-11-frontend-route-role-capability-inventory.json"
STANDARD = ROOT / "docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md"
OUTPUT = ROOT / "docs/audit/plans/2026-12-11-frontend-page-tier-checklist.json"
RUNTIME_EVIDENCE = ROOT / "docs/audit/evidence/2026-12-11-orders-institutional-run.json"
MOCKED_E2E_ROUTE_EVIDENCE = {
    "/dashboard": "critical trader pages open directly and reach their page-level headings",
    "/trade": "critical trader pages open directly and reach their page-level headings",
    "/terminal": "critical trader pages open directly and reach their page-level headings",
    "/trading-terminal": "critical trader pages open directly and reach their page-level headings",
    "/positioning": "critical trader pages open directly and reach their page-level headings",
    "/risk-calculator": "critical trader pages open directly and reach their page-level headings",
    "/assistant": "critical trader pages open directly and reach their page-level headings",
    "/admin/assistant": "superadmin lands on the separate Admin Assistant page",
    "/orders": "cold direct link empty state; mocked API failure is distinct from empty",
    "/orders/:id": "a blotter record drills into its detail and returns to the originating list",
}
RUNTIME_GAP = (
    "No authenticated, route-by-route browser run against a reachable approved "
    "backend was captured. Static inventory and unit tests do not establish this method."
)

TIER1_METHODS = set(range(1, 31))
TIER2_METHODS = {*range(1, 11), *range(15, 21), 26, 29, 30}
TIER3_METHODS = {1, 2, 3, 4, 6, 16, 26, 29}


def assign_tier(route: dict[str, Any]) -> str:
    path = str(route.get("route", ""))
    group = str(route.get("group") or "").lower()
    # Keep the high-criticality tier aligned to the standard's named jobs.
    # Exact/anchored routes avoid accidental matches such as Risk Disclosure,
    # Copy Trading, and dashboard/reliability being mistaken for the main dashboard.
    tier1_exact = {
        "/assistant",
        "/admin/assistant",
        "/dashboard",
        "/orders",
        "/positioning",
        "/risk-calculator",
        "/terminal",
        "/trade",
        "/trading-terminal",
        "/bot",
    }
    # Their taxonomy/group names can be non-obvious in the inventory, but the
    # institutional standard explicitly assigns these domains Tier 1.
    tier1_prefixes = ("/orders/", "/positions/")
    tier1_groups = {"risk"}
    tier1_exact.update({"/wallet", "/profile", "/settings", "/kyc", "/sub-accounts", "/upgrade", "/notifications"})
    if path in tier1_exact or group in tier1_groups or path.startswith(tier1_prefixes):
        return "Tier 1"
    # The standard puts analytics, backtesting, AI and admin/superadmin consoles in Tier 2.
    tier2_groups = {"analytics", "ai", "strategy", "operations", "superadmin", "admin", "intelligence"}
    tier2_prefixes = (
        "/admin",
        "/master-control",
        "/ai",
        "/ml",
        "/analytics",
        "/backtest",
        "/replay",
        "/ab-testing",
        "/reliability",
        "/security",
    )
    tier2_exact = {"/dashboard/reliability"}
    if group in tier2_groups or path in tier2_exact or path.startswith(tier2_prefixes):
        return "Tier 2"
    return "Tier 3"


def parse_methods() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    in_table = False
    for line in STANDARD.read_text(encoding="utf-8").splitlines():
        if line.startswith("| # | Method | What to do | Pass means |"):
            in_table = True
            continue
        if in_table:
            if not line.startswith("|"):
                break
            parts = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(parts) != 4 or parts[0] == "#" or parts[0].startswith("-"):
                continue
            method_id = parts[0].strip(" `")
            if method_id.isdigit() or method_id == "P":
                rows.append({"id": method_id, "method": parts[1], "procedure": parts[2], "pass_criteria": parts[3]})
    if len([m for m in rows if m["id"].isdigit()]) != 30 or not any(m["id"] == "P" for m in rows):
        raise ValueError("Could not parse the complete 30-method plus persistence standard")
    return rows


def _runtime_method_results() -> dict[str, dict[str, dict[str, Any]]]:
    """Load route/method evidence without upgrading partial evidence to a score."""
    if not RUNTIME_EVIDENCE.exists():
        return {}
    report = json.loads(RUNTIME_EVIDENCE.read_text(encoding="utf-8"))
    route = str(report.get("route", ""))
    methods = report.get("methods", {})
    if not route or not isinstance(methods, dict):
        raise ValueError(f"Invalid runtime evidence format: {RUNTIME_EVIDENCE}")
    allowed = {"PASS", "PARTIAL", "FAIL", "BLOCKED", "NOT APPLICABLE", "NOT RUN"}
    for method_id, result in methods.items():
        if not isinstance(result, dict) or result.get("status") not in allowed:
            raise ValueError(f"Invalid runtime method result for {route} method {method_id}")
        if not isinstance(result.get("evidence", []), list):
            raise ValueError(f"Evidence must be a list for {route} method {method_id}")
    return {route: methods}


def build_checklist() -> dict[str, Any]:
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    methods = parse_methods()
    runtime = _runtime_method_results()
    result_routes = []
    for route in inventory["routes"]:
        tier = assign_tier(route)
        included = TIER1_METHODS if tier == "Tier 1" else TIER2_METHODS if tier == "Tier 2" else TIER3_METHODS
        route_methods = [m for m in methods if m["id"] == "P" or int(m["id"]) in included]
        result_routes.append(
            {
                "route": route["route"],
                "label": route.get("label"),
                "nav_group": route.get("group"),
                "tier": tier,
                "inventory_runtime_verified": bool(route.get("runtime_verified", False)),
                "mocked_e2e_evidence": (
                    {
                        "status": "PASS (API-mocked only)",
                        "suite": "frontend/e2e/orders_mocked_runtime.spec.ts",
                        "scenario": MOCKED_E2E_ROUTE_EVIDENCE[str(route["route"])],
                        "scope_note": "Every API call intercepted; this does not establish backend readiness or pass an institutional method.",
                    }
                    if str(route["route"]) in MOCKED_E2E_ROUTE_EVIDENCE
                    else {"status": "NOT RUN"}
                ),
                "score_out_of_24": None,
                "score_status": "NOT RUN",
                "score_not_run_reason": (
                    runtime.get(str(route["route"]), {}).get("score", {}).get("reason", RUNTIME_GAP)
                    if str(route["route"]) in runtime
                    else RUNTIME_GAP
                ),
                "checks": [
                    {
                        **method,
                        **runtime.get(str(route["route"]), {}).get(method["id"], {}),
                        "status": runtime.get(str(route["route"]), {}).get(method["id"], {}).get("status", "NOT RUN"),
                        "evidence": runtime.get(str(route["route"]), {}).get(method["id"], {}).get("evidence", []),
                        **(
                            {"not_run_reason": RUNTIME_GAP}
                            if method["id"] not in runtime.get(str(route["route"]), {})
                            else {}
                        ),
                    }
                    for method in route_methods
                ],
            }
        )
    return {
        "title": "Frontend route page-tier verification worklist",
        "as_of": "2026-12-11",
        "status": "NOT RUN worklist; not runtime evidence",
        "sources": [str(INVENTORY.relative_to(ROOT)), str(STANDARD.relative_to(ROOT))],
        "route_count": len(result_routes),
        "method_definition_count": len(methods),
        "tiering_note": "Tier 1 follows the institutional standard's trading, orders, positions, risk, engine, account/money, dashboard and assistant domains (including /bot, /correlation, /prop-firm, wallet/profile/settings/KYC/sub-accounts/upgrade/notifications). Tier 2 follows analytics, backtesting, ML/AI and admin/superadmin consoles, with route exceptions for both assistant pages and main dashboard. Unlisted routes default to Tier 3. Tier assignment is explicit; runtime checks stay NOT RUN until captured.",
        "backend_runtime_note": RUNTIME_GAP,
        "routes": result_routes,
    }


def is_current() -> bool:
    rendered = json.dumps(build_checklist(), indent=2, ensure_ascii=False) + "\n"
    return OUTPUT.exists() and OUTPUT.read_text(encoding="utf-8") == rendered


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed worklist is stale")
    args = parser.parse_args()
    rendered = json.dumps(build_checklist(), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if not is_current():
            print(f"STALE: regenerate {OUTPUT.relative_to(ROOT)}")
            return 1
        print(f"current: {OUTPUT.relative_to(ROOT)}")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(rendered, encoding="utf-8")
    routes = json.loads(rendered)["routes"]
    counts: dict[str, int] = {}
    for route in routes:
        counts[route["tier"]] = counts.get(route["tier"], 0) + 1
    print(
        f"wrote {OUTPUT.relative_to(ROOT)}: {len(routes)} routes; "
        + ", ".join(f"{tier} {count}" for tier, count in sorted(counts.items()))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
