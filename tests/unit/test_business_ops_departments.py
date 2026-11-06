"""Cluster B, Business Operations. Spec §4.

Every spec skill is declared. Only deterministic skills have handlers. The
rest are refused by the bus. Each handler is checked against a value worked
out by hand, and each refusal path is checked as well.
"""

from __future__ import annotations

import math

import pytest

from ai.departments import (
    DEPARTMENTS,
    PERMISSIONS_VERSION,
    all_actions,
    build_tool_bus,
    implemented_actions,
)
from ai.departments import business_ops as bo

SPEC_SKILLS = {
    "design": {
        "frontend-design",
        "web-artifacts",
        "dashboard-builder",
        "algorithmic-art",
        "brand-system",
        "viz-generator",
    },
    "marketing_content": {
        "seo-audit",
        "ai-search-ranking",
        "ad-creative",
        "content-strategy",
        "email-sequences",
        "market-psychology",
    },
    "social_comms": {
        "social-posts",
        "video-scripts",
        "copywriting",
        "pillar-content",
        "investor-updates",
        "press-response",
    },
    "corporate_finance": {
        "dcf-model",
        "pitch-deck",
        "pricing-strategy",
        "comps-analysis",
        "runway-forecast",
        "cap-table",
    },
    "legal": {"contract-review", "nda-triage", "ip-protection", "regulatory-tracking", "docx-redline", "data-privacy"},
    "client_operations": {
        "sop-builder",
        "incident-postmortem",
        "support-triage",
        "tenant-provisioning",
        "internal-comms",
        "payment-reconciliation",
    },
}
WIRED = {
    "brand-system",
    "seo-audit",
    "dcf-model",
    "pricing-strategy",
    "comps-analysis",
    "runway-forecast",
    "cap-table",
    "nda-triage",
    "sop-builder",
    "incident-postmortem",
    "payment-reconciliation",
}
EXTERNAL = {
    "social-posts",
    "press-response",
    "investor-updates",
    "email-sequences",
    "ad-creative",
    "tenant-provisioning",
    "internal-comms",
    "support-triage",
    "docx-redline",
}


# ── directory ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("dept", sorted(SPEC_SKILLS))
def test_every_spec_skill_is_declared(dept):
    declared = {a.name.split(".", 1)[1].replace("_", "-") for a in DEPARTMENTS[dept].actions}
    assert declared == SPEC_SKILLS[dept]


def test_wired_skills_are_exactly_the_deterministic_ones():
    spec_names = set().union(*SPEC_SKILLS.values())
    impl = {a.name.split(".", 1)[1].replace("_", "-") for a in implemented_actions()} & spec_names
    assert impl == WIRED


def test_external_skills_require_approval_and_are_unwired():
    by_name = {
        a.name.split(".", 1)[1].replace("_", "-"): a for a in all_actions() if a.name.split(".")[0] in SPEC_SKILLS
    }
    for skill in EXTERNAL:
        assert by_name[skill].requires_approval is True, skill
        assert by_name[skill].handler is None, skill


def test_permissions_version_was_bumped():
    assert "cluster-b-business-ops" in PERMISSIONS_VERSION


@pytest.mark.parametrize("name", ["marketing_content.copywriting", "social_comms.social_posts"])
def test_unwired_skill_is_refused_by_the_bus_not_run(name):
    from ai.tools.bus import ToolDenied

    bus = build_tool_bus()
    try:
        result = bus.invoke(name, operator="test", allowed_actions={name})
    except ToolDenied:
        return
    assert result.allowed is False and result.value is None


def test_cluster_b_awareness_is_recorded_as_prose_not_as_watched():
    from tests.unit.test_department_awareness import PROSE_AWARENESS, UNWATCHED_CLUSTER_B

    for key in SPEC_SKILLS:
        assert DEPARTMENTS[key].awareness, key
        assert key in PROSE_AWARENESS, key
        # These departments have some wired watchers; their remaining triggers stay prose.
        if key not in {"legal", "client_operations"}:
            assert key in UNWATCHED_CLUSTER_B, key


# ── design ───────────────────────────────────────────────────────────────────


def test_black_on_white_is_maximum_contrast():
    out = bo.brand_system(foreground="#000000", background="#ffffff")
    assert out["ratio"] == 21.0 and out["passed"] is True


def test_low_contrast_fails_aa():
    out = bo.brand_system(foreground="#777777", background="#ffffff")
    assert out["passed"] is False and out["ratio"] < 4.5


def test_short_hex_is_accepted():
    assert bo.brand_system(foreground="#fff", background="#000")["ratio"] == 21.0


def test_bad_colour_is_unavailable():
    assert bo.brand_system(foreground="blue", background="#fff")["available"] is False


# ── marketing ────────────────────────────────────────────────────────────────

GOOD_PAGE = (
    "<html><head><title>Forex signals for working traders today</title>"
    '<meta name="description" content="' + "x" * 100 + '"></head>'
    '<body><h1>Trade</h1><img src="a.png" alt="chart"></body></html>'
)


def test_clean_page_has_no_findings():
    out = bo.seo_audit(html=GOOD_PAGE)
    assert out["findings"] == [] and out["h1_count"] == 1


def test_missing_parts_are_each_reported():
    out = bo.seo_audit(html="<html><body><h1>a</h1><h1>b</h1><img src='x'></body></html>")
    text = " ".join(out["findings"])
    assert "no <title>" in text and "No meta description" in text
    assert "2 <h1>" in text and "1 of 1 images" in text


def test_seo_needs_html():
    assert bo.seo_audit(html="   ")["available"] is False


# ── corporate finance ────────────────────────────────────────────────────────


def test_dcf_of_one_year_at_ten_percent():
    out = bo.dcf_model(cash_flows=[110.0], discount_rate=0.10)
    assert out["present_value"] == pytest.approx(100.0)


def test_dcf_refuses_rate_at_minus_one_and_nan_flows():
    assert bo.dcf_model(cash_flows=[1.0], discount_rate=-1.0)["available"] is False
    assert bo.dcf_model(cash_flows=[math.nan], discount_rate=0.1)["available"] is False
    assert bo.dcf_model(cash_flows=[], discount_rate=0.1)["available"] is False


def test_runway_is_cash_over_burn():
    assert bo.runway_forecast(cash=120_000, monthly_burn=10_000)["months"] == 12.0


def test_no_burn_is_no_runway_limit_not_infinity():
    out = bo.runway_forecast(cash=50_000, monthly_burn=0)
    assert out["months"] is None and out["available"] is True


def test_negative_cash_is_refused():
    assert bo.runway_forecast(cash=-1, monthly_burn=10)["available"] is False


def test_margin_and_below_cost_flag():
    out = bo.pricing_strategy(unit_cost=60, price=100)
    assert out["gross_margin"] == pytest.approx(0.4) and out["below_cost"] is False
    assert bo.pricing_strategy(unit_cost=120, price=100)["below_cost"] is True


def test_comps_median_and_range():
    out = bo.comps_analysis(multiples=[10, 20, 40])
    assert out["median"] == 20 and out["low"] == 10 and out["high"] == 40


def test_comps_refuses_non_positive():
    assert bo.comps_analysis(multiples=[10, 0])["available"] is False


def test_cap_table_dilution():
    out = bo.cap_table(holdings={"founder": 800, "seed": 200}, new_shares=1000)
    assert out["before"]["founder"] == pytest.approx(0.8)
    assert out["after"]["founder"] == pytest.approx(0.4)
    # New shares go to new holders who are not in `holdings`, so the existing
    # holders together keep total_before / total_after.
    assert sum(out["after"].values()) == pytest.approx(1000 / 2000)


def test_cap_table_refuses_empty_book():
    assert bo.cap_table(holdings={})["available"] is False
    assert bo.cap_table(holdings={"a": 0})["available"] is False


# ── legal ────────────────────────────────────────────────────────────────────


def test_nda_with_all_clauses_has_nothing_missing():
    text = (
        "Confidential Information means ... The Term is two years. Exclusions: publicly available info. "
        "On termination, return or destroy all materials. This Agreement is governed by the laws of England."
    )
    out = bo.nda_triage(text=text)
    assert out["missing"] == []


def test_nda_missing_clauses_are_named():
    out = bo.nda_triage(text="Confidential Information means ...")
    assert "governing law" in out["missing"]
    assert "definition of confidential information" in out["present"]


def test_nda_refuses_empty_text():
    assert bo.nda_triage(text="  ")["available"] is False


# ── client and operations ────────────────────────────────────────────────────


def test_reconciliation_matches_and_reports_both_sides():
    out = bo.payment_reconciliation(
        ledger=[{"reference": "A", "amount": 10}, {"reference": "B", "amount": 5}],
        bank=[{"reference": "A", "amount": 10}, {"reference": "C", "amount": 7}],
    )
    assert out["matched"] == 1
    assert out["unmatched_ledger"] == [{"reference": "B", "amount": 5.0}]
    assert out["unmatched_bank"] == [{"reference": "C", "amount": 7.0}]
    assert out["reconciled"] is False


def test_reconciliation_amount_must_match_not_just_reference():
    out = bo.payment_reconciliation(ledger=[{"reference": "A", "amount": 10}], bank=[{"reference": "A", "amount": 11}])
    assert out["matched"] == 0 and out["reconciled"] is False


def test_reconciliation_identical_books_reconcile():
    rows = [{"reference": "A", "amount": 10}]
    assert bo.payment_reconciliation(ledger=rows, bank=rows)["reconciled"] is True


def test_sop_keeps_the_steps_given_and_invents_none():
    out = bo.sop_builder(title="Refund", steps=["Check order", "  ", "Issue refund"])
    assert out["steps"] == 2 and "1. Check order" in out["markdown"] and "2. Issue refund" in out["markdown"]


def test_postmortem_is_in_time_order_and_leaves_causes_to_people():
    out = bo.incident_postmortem(
        title="Outage",
        timeline=[{"at": "2026-10-02T10:00", "event": "second"}, {"at": "2026-10-02T09:00", "event": "first"}],
    )
    md = out["markdown"]
    assert md.index("first") < md.index("second")
    assert "To be written by the people who were there" in md


def test_postmortem_refuses_empty_timeline():
    assert bo.incident_postmortem(title="x", timeline=[])["available"] is False
