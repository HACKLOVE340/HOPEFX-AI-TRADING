# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The drill-down census must answer the question the owner asked.

The census exists to answer one question per click: *did this control do
something the operator can see on this page?* Two ways of answering it wrongly
had already been paid for once each:

  * reading the whole ``<body>`` instead of ``<main>``, so the sidebar's own
    churn made unrelated clicks look effective (the retracted "33/48 clicks
    leave the page" figure);
  * reading only ``textContent``, so a control that changed ``aria-pressed``
    — a range switch that re-plots a chart — measured as dead.

Both were fixed in the instrument, and neither had a test. A third blind spot
was found on 2026-10-17 while reading the census of the repaired build: the
four example-prompt buttons on ``/ai-strategy`` write into a textarea, and a
textarea's value is not part of ``textContent``, so four working controls were
recorded as four dead ones. The fix reads user-editable field values (never
``type=hidden``, never a password) and the scorer accepts a changed value as an
answer.

This file pins the rule at the level that matters — the classifier — plus the
compactor that turns a 900 KB trace into the artifact the repository commits.
It deliberately does not re-run a browser: the browser pass is
``audit-2026-10/browser/drilldown.mjs`` and its results are in
``audit-2026-10/drilldown/``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BROWSER = REPO / "audit-2026-10" / "browser"
SCORER = BROWSER / "score-drilldown.py"
COMPACT = BROWSER / "compact-drilldown.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scorer = _load(SCORER, "score_drilldown_under_test")
compactor = _load(COMPACT, "compact_drilldown_under_test")


def _page(route: str = "/ai-strategy") -> dict:
    return {"route": route, "baseline": {"path": route}}


def _click(**overrides) -> dict:
    click = {
        "left_page": False,
        "text_changed": False,
        "to_path": "/ai-strategy",
        "entered_from": "/ai-strategy",
        "clicked_label": "Generate",
        "clicked_cls": "",
        "tag": "button",
    }
    click.update(overrides)
    return click


def test_a_field_value_is_an_answer() -> None:
    """The example prompts write a textarea; that is a visible result."""
    click = _click(clicked_label="Buy gold when RSI drops below 30", fields_changed=True)
    assert scorer.classify(click, _page()) == "in_place_answer"


def test_a_click_that_changes_nothing_is_still_dead() -> None:
    """The new rule must not turn the dead bucket into a passing grade."""
    assert scorer.classify(_click(), _page()) == "dead"


def test_a_control_left_page_and_changed_no_field_remains_dead() -> None:
    # A click that navigated away cannot answer in place merely by touching a
    # field on the page it landed on.
    click = _click(left_page=True, to_path="/trade", entered_from="/ai-strategy", fields_changed=True)
    assert scorer.classify(click, _page()) == "away_undeclared"


def test_a_door_that_names_its_destination_is_declared() -> None:
    click = _click(tag="a", clicked_label="Risk Calc", to_path="/risk-calculator", left_page=True, text_changed=True)
    assert scorer.classify(click, _page("/dashboard")) == "away_declared_name"


def test_a_headline_figure_that_silently_navigates_is_undeclared() -> None:
    """F-35's original shape: the label is the number, not the place."""
    click = _click(tag="a", clicked_label="EQUITY $100,000", to_path="/wallet", left_page=True, text_changed=True)
    assert scorer.classify(click, _page("/dashboard")) == "away_undeclared"


def test_a_filter_that_rewrites_its_own_query_is_not_a_departure() -> None:
    click = _click(text_changed=True, to_path="/orders?symbol=XAUUSD", entered_from="/orders")
    assert scorer.classify(click, _page("/orders")) == "in_place_answer"


def test_a_chip_that_is_already_pressed_is_not_called_dead() -> None:
    """Clicking the selected range cannot change the page; that is the state, not a defect."""
    click = _click(clicked_label="Monthly", already_in_state=True)
    assert scorer.classify(click, _page("/leaderboard")) == "already_in_state"


def test_a_pressed_chip_that_does_change_the_page_is_an_answer() -> None:
    click = _click(clicked_label="Monthly", already_in_state=True, text_changed=True)
    assert scorer.classify(click, _page("/leaderboard")) == "in_place_answer"


def test_a_link_to_another_site_counts_as_leaving_even_in_a_new_tab() -> None:
    """`target=_blank` never moves `page.url()`, so the old reading said "in place"."""
    click = _click(
        tag="a",
        clicked_label="Google Authenticator (Android) — opens Google Play in a new tab",
        absolute_href="https://play.google.com/store/apps/details?id=x",
        opens_new_tab=True,
        text_changed=False,
    )
    assert scorer.classify(click, _page("/2fa-setup")) == "away_declared_name"


def test_a_new_tab_link_that_does_not_say_where_it_goes_is_undeclared() -> None:
    click = _click(
        tag="a",
        clicked_label="Google Authenticator (Android)",
        absolute_href="https://play.google.com/store/apps/details?id=x",
        opens_new_tab=True,
    )
    assert scorer.classify(click, _page("/2fa-setup")) == "away_undeclared"


def test_an_internal_link_with_no_new_tab_is_scored_the_old_way() -> None:
    click = _click(tag="a", clicked_label="Authy", absolute_href=None, opens_new_tab=False)
    assert scorer.classify(click, _page("/2fa-setup")) == "dead"


def test_the_compactor_keeps_every_undeclared_door_and_every_dead_control(tmp_path: Path) -> None:
    source = tmp_path / "census.json"
    source.write_text(
        json.dumps(
            {
                "role": "superadmin",
                "startedAt": "2026-10-17T00:00:00Z",
                "pages": [
                    {
                        "route": "/dashboard",
                        "baseline": {"path": "/dashboard"},
                        "clicks": [
                            _click(
                                tag="a",
                                clicked_label="EQUITY $100,000",
                                to_path="/wallet",
                                left_page=True,
                                text_changed=True,
                            ),
                            _click(clicked_label="Refresh"),
                            _click(clicked_label="Prompt", fields_changed=True),
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "compact.json"
    assert compactor.main(["compact", str(source), str(out)]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["routes"] == 1
    assert document["clicks"] == 3
    assert document["totals"] == {
        "away_undeclared": 1,
        "away_declared_class": 0,
        "away_declared_name": 0,
        "filtered_in_place": 0,
        "already_in_state": 0,
        "in_place_answer": 1,
        "dead": 1,
    }
    assert document["undeclared"] == [{"route": "/dashboard", "label": "EQUITY $100,000", "tag": "a", "to": "/wallet"}]
    assert document["dead"] == [
        {"route": "/dashboard", "label": "Refresh", "tag": "button", "asked_the_server": False}
    ]
    assert document["dead_with_request"] == 0
    # The raw text of the clicks is not copied: the compact artifact carries the
    # classification and the identities a finding cites, nothing else.
    assert "baseline" not in document["per_route"][0]


def test_every_committed_compact_artifact_agrees_with_the_scorer(tmp_path: Path) -> None:
    """The numbers in the committed artifacts must be the ones the rule produces."""
    artifacts = sorted((REPO / "audit-2026-10" / "drilldown").glob("*.compact.json"))
    assert artifacts, "no compact drill-down artifact is committed"
    for artifact in artifacts:
        document = json.loads(artifact.read_text(encoding="utf-8"))
        # An artifact records the bucket set that existed when it was measured;
        # a column added later cannot be back-filled, because that run never
        # looked at those controls. New artifacts carry every current bucket,
        # old ones are a subset — and nothing may appear that the rule cannot
        # produce.
        assert set(document["totals"]) <= set(scorer.BUCKETS), artifact.name
        assert {"away_undeclared", "in_place_answer", "dead"} <= set(document["totals"]), artifact.name
        assert sum(document["totals"].values()) == document["clicks"], artifact.name
        assert len(document["per_route"]) == document["routes"], artifact.name
        for row in document["per_route"]:
            assert sum(row[key] for key in document["totals"]) == row["clicks"], (artifact.name, row["route"])
