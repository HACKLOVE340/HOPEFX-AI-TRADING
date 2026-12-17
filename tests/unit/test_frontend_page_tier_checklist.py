"""The page-tier checklist must enumerate work without inventing evidence."""

from scripts import frontend_page_tier_checklist as checklist


def test_every_inventory_route_has_a_complete_not_run_tier_worklist() -> None:
    report = checklist.build_checklist()
    source_routes = {row["route"] for row in __import__("json").loads(checklist.INVENTORY.read_text())["routes"]}
    assert {row["route"] for row in report["routes"]} == source_routes
    assert report["route_count"] == len(source_routes)
    assert report["status"].startswith("NOT RUN")
    for route in report["routes"]:
        expected_numbers = (
            checklist.TIER1_METHODS
            if route["tier"] == "Tier 1"
            else checklist.TIER2_METHODS
            if route["tier"] == "Tier 2"
            else checklist.TIER3_METHODS
        )
        expected = {str(method_id) for method_id in expected_numbers}
        method_ids = {check["id"] for check in route["checks"] if check["id"].isdigit()}
        assert method_ids == expected
        assert "P" in {check["id"] for check in route["checks"]}
        assert route["score_out_of_24"] is None
        if route["route"] == "/orders":
            assert route["score_status"] == "NOT RUN"
            assert any(check["status"] == "PASS" for check in route["checks"])
            assert any(check["status"] == "FAIL" for check in route["checks"])
        else:
            assert route["score_status"] == "NOT RUN"
            assert all(check["status"] == "NOT RUN" and check["not_run_reason"] for check in route["checks"])


def test_explicit_trade_and_admin_routes_receive_the_standard_tiers() -> None:
    report = {row["route"]: row for row in checklist.build_checklist()["routes"]}
    assert report["/terminal"]["tier"] == "Tier 1"
    assert report["/trade"]["tier"] == "Tier 1"
    assert report["/orders"]["tier"] == "Tier 1"
    assert report["/ai-core"]["tier"] == "Tier 2"
    assert report["/admin/assistant"]["tier"] == "Tier 1"
    assert report["/dashboard/reliability"]["tier"] == "Tier 2"
    assert report["/risk-disclosure"]["tier"] == "Tier 3"
    assert report["/copy-trading"]["tier"] == "Tier 3"
    assert report["/wallet"]["tier"] == "Tier 1"
    assert report["/profile"]["tier"] == "Tier 1"
    assert report["/settings"]["tier"] == "Tier 1"
    assert report["/notifications"]["tier"] == "Tier 1"
    assert report["/academy"]["tier"] == "Tier 3"


def test_mocked_browser_evidence_does_not_upgrade_institutional_method_status() -> None:
    routes = {row["route"]: row for row in checklist.build_checklist()["routes"]}
    assert routes["/orders"]["mocked_e2e_evidence"]["status"] == "PASS (API-mocked only)"
    assert routes["/orders/:id"]["mocked_e2e_evidence"]["status"] == "PASS (API-mocked only)"
    assert routes["/risk-calculator"]["mocked_e2e_evidence"]["status"] == "PASS (API-mocked only)"
    assert routes["/positions/:id"]["mocked_e2e_evidence"]["status"] == "NOT RUN"
    assert routes["/bot"]["tier"] == "Tier 1"
    assert routes["/correlation"]["tier"] == "Tier 1"
    assert routes["/prop-firm"]["tier"] == "Tier 1"
    assert routes["/sub-accounts"]["tier"] == "Tier 1"
    assert routes["/ai-core"]["tier"] == "Tier 2"
    assert routes["/orders"]["score_status"] == "NOT RUN"
    assert any(check["status"] == "PASS" for check in routes["/orders"]["checks"])


def test_runtime_evidence_is_attached_without_awarding_a_route_score() -> None:
    report = {row["route"]: row for row in checklist.build_checklist()["routes"]}
    orders = report["/orders"]
    methods = {row["id"]: row for row in orders["checks"]}
    assert methods["1"]["status"] == "PASS"
    assert methods["20"]["status"] == "FAIL"
    assert methods["20"]["evidence"]
    assert methods["30"]["status"] == "BLOCKED"
    assert orders["score_out_of_24"] is None
    assert orders["score_status"] == "NOT RUN"


def test_generator_check_matches_the_checked_in_artifact() -> None:
    assert checklist.is_current()
