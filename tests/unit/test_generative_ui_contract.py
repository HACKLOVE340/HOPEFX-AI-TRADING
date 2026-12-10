"""ui/1.0: the descriptor contract the server builds and the browser re-checks.

Every fixture here is SYNTHETIC: invented numbers that are not market data,
balances or measurements of anything.
"""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from ai.generative_ui.schema import (
    CATALOGUE,
    PROPS,
    ActionId,
    ComponentId,
    UIDescriptor,
    json_schema,
)

PROV = {"tool": "assistant.risk_status", "endpoint": "/api/trading/risk", "read_at": "2026-12-07T00:00:00+00:00"}


def _card(**over):
    base = {
        "id": "risk_status-0-abc",
        "component": "metric_card",
        "title": "Account risk",
        "provenance": PROV,
        "props": {"metrics": [{"key": "balance", "label": "Balance", "value": 1.0, "format": "currency"}]},
    }
    base.update(over)
    return base


def test_the_catalogue_is_the_owner_specs_fifteen_components():
    assert sorted(CATALOGUE.values()) == [f"GUI-{n:03d}" for n in range(1, 16)]
    assert set(PROPS) == set(ComponentId)


def test_the_action_vocabulary_is_closed_and_moves_nothing():
    assert {a.value for a in ActionId} == {
        "open_drilldown",
        "rerun_tool",
        "open_fullscreen",
        "open_floating",
        "pin_to_workspace",
        "copy_values",
        "request_operation",
    }
    forbidden = ("order", "close", "cancel", "withdraw", "deposit", "promote", "activate", "kill", "limit", "live")
    for action in ActionId:
        assert not any(word in action.value for word in forbidden), action


def test_a_valid_card_round_trips():
    card = UIDescriptor.model_validate(_card()).model_dump(mode="json")
    assert card["schema_version"] == "1.0"
    assert UIDescriptor.model_validate(card).model_dump(mode="json") == card


@pytest.mark.parametrize("smuggled", ["html", "url", "method", "body", "script", "style"])
def test_an_unknown_key_is_refused_not_ignored(smuggled):
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(**{smuggled: "<script>alert(1)</script>"}))


def test_an_unknown_prop_is_refused():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(
            _card(props={"metrics": [{"key": "a", "label": "A", "value": 1}], "onclick": "steal()"})
        )


def test_an_unknown_component_is_refused():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(component="iframe_panel"))


def test_a_drilldown_must_be_a_catalogued_page():
    UIDescriptor.model_validate(_card(drilldown={"route": "/portfolio", "label": "Open Portfolio"}))
    for route in ("https://evil.example/", "javascript:alert(1)", "/not-a-page", "//evil.example"):
        with pytest.raises(ValidationError):
            UIDescriptor.model_validate(_card(drilldown={"route": route, "label": "x"}))


def test_a_drilldown_query_is_plain_tokens():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(
            _card(drilldown={"route": "/portfolio", "label": "x", "query": {"next": "https://evil.example"}})
        )


def test_provenance_names_a_platform_route_never_an_external_url():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(provenance={**PROV, "endpoint": "https://evil.example/api"}))


def test_a_data_card_without_provenance_is_refused():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(provenance=None))


def test_an_unavailable_card_must_say_why():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(state="unavailable"))
    UIDescriptor.model_validate(_card(state="unavailable", state_reason="Unavailable, because no broker"))


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_metric_is_finite_or_missing(bad):
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(props={"metrics": [{"key": "a", "label": "A", "value": bad}]}))


def test_chart_times_must_strictly_increase():
    candles = [{"t": 2, "o": 1, "h": 1, "l": 1, "c": 1}, {"t": 1, "o": 1, "h": 1, "l": 1, "c": 1}]
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(
            _card(
                component="chart_panel",
                props={"series": [{"id": "p", "label": "SYNTHETIC", "kind": "candlestick", "candles": candles}]},
            )
        )


def test_containers_do_not_nest():
    child = _card()
    carousel = {
        "id": "c1",
        "component": "conversation_carousel",
        "title": "two",
        "props": {"children": [child, child]},
    }
    UIDescriptor.model_validate(carousel)
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate({**carousel, "id": "c2", "props": {"children": [carousel, child]}})


def test_an_operation_is_offered_only_through_a_confirmation_card_or_form():
    with pytest.raises(ValidationError):
        UIDescriptor.model_validate(_card(actions=[{"id": "request_operation", "label": "Run"}]))


def test_the_published_json_schema_covers_every_component():
    schema = json_schema()
    assert set(schema["props"]) == {c.value for c in ComponentId}
    assert schema["envelope"]["properties"]["schema_version"]["const"] == "1.0"
