"""
Panel evidence — where a panel's numbers come from, as an answerable reference.

WP-08. The audit's F-37 finding is that capability on this platform is presented
as prose rather than as displays; research C12 asks for the other half of the
same thing — that a panel can *account for itself*, so an operator (or the
assistant) can ask "where did this number come from" and get something better
than a shrug. This module is the answer, and it renders nothing: it is a contract
that a future inspector surface, or the AI assistant, can cite.

**The registry is not typed by hand.** `scripts/build_panel_registry.py` derives
it from `audit-2026-10/spec/DISPLAY-PLAN.md`, which already names the endpoints
that would feed each of its 64 panels. `api/panel_registry.json` is therefore a
generated artefact, and `--check` on that script proves it is current.

**A panel may not cite an endpoint the platform does not serve.** The check runs
at app-assembly time against the *running* app's own route table, and it fails
closed: an unresolvable citation raises during assembly rather than being
reported as a 200 with a broken reference in it. The route table is walked with
`core.router_registry.iter_api_routes`, and that is not a detail — this
repository already documents (in that function) that walking `app.routes` for
`APIRoute` instances "silently sees almost nothing" in this Starlette version.
Measured: a naive walk finds **2** `/api/*` routes where the real table holds
**2107**. The first draft of the WP-08 measurement used the naive walk and
concluded that all 206 panel citations were unresolvable, which was an artefact
of the instrument and not a fact about the platform.

**What it does not state, it does not state.** The plan is silent on a panel's
permission, source dataset, model version and related entity ids. Rather than
filling those with something plausible, the registry carries null and the
response names them in `unstated`, so a caller can tell "not declared" from
"declared and empty".

**Freshness is measured, never assumed.** The state comes from the platform's
one existing freshness authority — `data_layer.orchestrator.get_feed_outage_status`,
the same source `/api/data-layer/feed-status` serves — plus the safety flags that
say whether this deployment is trading live or on paper. If the probe cannot
answer, the state is `unavailable`. It is never `live` on the evidence that
something failed (repository rule 2: an unmeasured value is absent, never a
comfortable zero — and the same rule applies to a comfortable "live").
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Iterable

from fastapi import APIRouter, Depends, HTTPException, status

from api.auth import TokenPayload, get_current_user

logger = logging.getLogger(__name__)

_REGISTRY_PATH = Path(__file__).with_name("panel_registry.json")


def _load_registry() -> dict[str, Any]:
    with open(_REGISTRY_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    panels = data.get("panels") or []
    if not panels:
        raise RuntimeError(
            f"panel registry at {_REGISTRY_PATH} is empty — run scripts/build_panel_registry.py"
        )
    return data


REGISTRY: dict[str, Any] = _load_registry()
PANELS: dict[str, dict[str, Any]] = {p["panel_id"]: p for p in REGISTRY["panels"]}
PANEL_IDS: list[str] = list(PANELS)

# ── endpoint resolution ──────────────────────────────────────────────────────

_PARAM = re.compile(r"\{[^}]+\}|:[A-Za-z_][A-Za-z0-9_]*")


def normalise_path(path: str) -> str:
    """A path shape, with every parameter folded to `{}`.

    The plan writes `/api/replay/sessions/:id`; Starlette registers
    `/api/replay/sessions/{session_id}`. Those are the same route, and a check
    that said otherwise would be measuring spelling.
    """
    return _PARAM.sub("{}", path).rstrip("/")


def route_table(routes: Iterable[Any]) -> dict[str, set[str]]:
    """`{normalised path: {HTTP methods}}` for the app's real API surface."""
    from core.router_registry import iter_api_routes

    table: dict[str, set[str]] = {}
    for route in iter_api_routes(routes):
        path = getattr(route, "path", "") or ""
        if not path.startswith("/api"):
            continue
        table.setdefault(normalise_path(path), set()).update(
            m.upper() for m in (getattr(route, "methods", None) or {"GET"})
        )
    return table


def problems_for_table(
    table: dict[str, set[str]], registry: dict[str, Any] | None = None
) -> dict[str, list[str]]:
    """Panels whose cited endpoints are absent from *table*, with the citations.

    Separate from `route_table` on purpose: the injection tests remove a route
    from a table and assert the panel that cited it is named. Injecting through
    `app.routes` instead would not work — `app.routes` holds opaque
    `_IncludedRouter` wrappers rather than `APIRoute`s, so "delete the route from
    the list" quietly deletes nothing and the test passes while measuring
    nothing. That is not hypothetical; it is what the first draft of this test
    did, and it is also why the walk is done by `iter_api_routes`.
    """
    panels = (registry or REGISTRY)["panels"]
    problems: dict[str, list[str]] = {}
    for panel in panels:
        missing = [e for e in panel["endpoints"] if normalise_path(e) not in table]
        if missing:
            problems[panel["panel_id"]] = missing
    return problems


def validate_registry(
    routes: Iterable[Any], registry: dict[str, Any] | None = None
) -> dict[str, list[str]]:
    """Panels whose cited endpoints the *app* does not serve.

    Empty dict means every citation resolves. This is the control: it can fail,
    and `test_panel_evidence_contract.py` proves it fails by naming the panel
    whose citation was removed.
    """
    return problems_for_table(route_table(routes), registry)


# ── freshness ────────────────────────────────────────────────────────────────

# The platform's feed states (data_layer/outage.py) mapped onto the vocabulary
# the plan asks for. `healthy` alone is not `live`: the supervisor also says
# whether the ticks it is holding are current, and a healthy feed of simulated
# prices must not be presented as live.
_FEED_STATE = {"healthy": "live", "degraded": "stale", "outage": "unavailable"}

# Endpoints that unambiguously deliver market data rather than stored records.
# A panel fed only by these can be described with a feed freshness; a panel fed
# by the ledger cannot, and says so instead of borrowing the feed's state.
_MARKET_DATA_PREFIXES = (
    "/api/trading/ohlcv",
    "/api/dom",
    "/api/orderflow",
    "/api/timesales",
    "/api/analysis",
    "/api/advanced",
    "/api/market-data",
    "/api/data-layer",
    "/api/microstructure",
    "/api/levels",
    "/api/trendlines",
    "/api/patterns",
    "/api/regime",
    "/api/trading/regime",
    "/api/replay/regimes",
)


def reads_market_data(panel: dict[str, Any]) -> bool:
    return any(e.startswith(_MARKET_DATA_PREFIXES) for e in panel["endpoints"])


def _price_source() -> dict[str, Any]:
    """The price engine's provenance, read exactly as `/feed-status` reads it.

    `price_source` is the platform's own answer to "are these prices real":
    `simulated` (model-generated), `live` (a provider is answering), or `none`.
    This is stronger evidence than the safety flags, and it already exists —
    so it is read rather than reinvented.

    An unreadable engine yields `price_source: None`, which the caller reports as
    absent. It is never rounded to "live".
    """
    try:
        from core.app_state import app_state

        engine = getattr(app_state, "price_engine", None)
        if engine is None or not hasattr(engine, "get_status"):
            return {"price_source": None, "reason": "no price engine is registered on app_state"}
        status = engine.get_status() or {}
        simulated = bool(status.get("simulated_active"))
        return {
            "price_source": "simulated"
            if simulated
            else ("live" if (status.get("primary_active") or status.get("fallback_active")) else "none"),
            "feed_mode": status.get("feed_mode"),
            "last_real_tick_age_s": status.get("last_real_tick_age_s"),
            "last_sim_tick_age_s": status.get("last_sim_tick_age_s"),
            "reason": None,
        }
    except Exception as exc:  # pragma: no cover - depends on engine availability
        return {"price_source": None, "reason": f"price engine unreadable: {type(exc).__name__}"}


def feed_freshness() -> dict[str, Any]:
    """The platform's measured feed state, in the vocabulary the plan asks for.

    The probe returns `{"health": {...}, "queue": {...}, "outage_since": ...}` —
    the feed state is nested under `health`, which is read here rather than
    assumed. (An earlier draft read `probe["state"]`, got `None`, and reported
    every panel as `unknown`; the shape was measured, not guessed.)

    States: `live` / `paper` (prices are simulated) / `delayed` / `stale` /
    `unavailable`. Only a healthy feed with a provider actually answering earns
    `live`.
    """
    basis = "data_layer.orchestrator.get_feed_outage_status()['health']"
    try:
        from data_layer.orchestrator import get_feed_outage_status

        probe = get_feed_outage_status()
        health = (probe or {}).get("health") or {}
    except Exception as exc:
        # A probe that cannot answer is 'unavailable'. Reporting 'live' here is
        # the one outcome this function must never produce.
        logger.warning("panel evidence: feed status probe failed: %s", exc)
        return {
            "state": "unavailable",
            "basis": f"{basis} raised {type(exc).__name__} — not measured, so not reported as live",
            "age_s": None,
            "as_of": None,
            "sources_up": None,
            "sources_total": None,
        }

    raw_state = str(health.get("state") or "").strip().lower()
    if not raw_state:
        return {
            "state": "unavailable",
            "basis": f"{basis} returned no state — not measured, so not reported as live",
            "age_s": None,
            "as_of": None,
            "sources_up": None,
            "sources_total": None,
        }

    state = _FEED_STATE.get(raw_state, "unavailable")
    note = f"{basis} → state={raw_state} is_live={bool(health.get('is_live'))}"
    engine: dict[str, Any] = {}

    if state == "live":
        engine = _price_source()
        source = engine.get("price_source")
        if source == "simulated":
            state = "paper"
            note += " — the price engine is serving its simulated feed, so these are not live prices"
        elif source == "live":
            note += " — the price engine reports a provider answering"
        else:
            state = "delayed"
            note += (
                " — the supervisor is receiving ticks, but the price engine reports "
                f"price_source={source!r} ({engine.get('reason') or 'no provider answering'})"
            )

    return {
        "state": state,
        "basis": note,
        "age_s": health.get("age_s"),
        "as_of": health.get("observed_at"),
        "sources_up": health.get("sources_up"),
        "sources_total": health.get("sources_total"),
        "price_source": engine.get("price_source"),
        "feed_mode": engine.get("feed_mode"),
        "last_real_tick_age_s": engine.get("last_real_tick_age_s"),
    }


# ── routes ───────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/api/evidence", tags=["Panel evidence"])


@router.get("/panels", summary="List the panels that can account for themselves")
async def list_panels(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Every registered panel, with the count of endpoints behind it.

    No panel here carries user data: the registry describes *surfaces*, not
    anybody's account. Reading it requires a token like every other API surface,
    and it returns nothing that differs per caller.
    """
    return {
        "count": len(PANELS),
        "generated_from": REGISTRY["generated_from"],
        "panels": [
            {
                "panel_id": p["panel_id"],
                "page": p.get("page"),
                "title": p["title"],
                "type": p["type"],
                "endpoint_count": len(p["endpoints"]),
            }
            for p in REGISTRY["panels"]
        ],
    }


@router.get("/panels/{panel_id}", summary="The evidence contract for one panel")
async def get_panel_evidence(
    panel_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Where this panel's numbers come from, and how current they are.

    Unknown ids answer 404 **and name the panels that do exist**, because the
    useful question after a miss is "then what is there?" — and a 404 that says
    only "not found" makes the caller guess.
    """
    panel = PANELS.get(panel_id)
    if panel is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "unknown_panel",
                "panel_id": panel_id,
                "known_panel_count": len(PANEL_IDS),
                "known_panel_ids": PANEL_IDS,
            },
        )

    # Resolved against the live app, per request, so the answer describes the
    # platform as it is now rather than as it was when the registry was built.
    from app import app as _app

    table = route_table(_app.routes)
    endpoints = [
        {
            "path": path,
            "resolves": normalise_path(path) in table,
            "methods": sorted(table.get(normalise_path(path), set())),
        }
        for path in panel["endpoints"]
    ]

    if reads_market_data(panel):
        freshness = feed_freshness()
    else:
        freshness = {
            "state": None,
            "basis": (
                "this panel is fed by stored records, not by the price feed — the platform "
                "exposes no per-record freshness probe for it, so no state is claimed"
            ),
            "age_s": None,
            "as_of": None,
            "sources_up": None,
            "sources_total": None,
        }

    return {
        "panel_id": panel["panel_id"],
        "title": panel["title"],
        "page": panel.get("page"),
        "page_class": panel.get("page_class"),
        "type": panel["type"],
        "type_basis": panel.get("type_basis"),
        "purpose": panel["purpose"],
        "controls": panel.get("controls"),
        "drill_down": panel.get("drill_down"),
        "endpoints": endpoints,
        "unresolved_endpoints": [e["path"] for e in endpoints if not e["resolves"]],
        "freshness": freshness,
        # The plan does not state these. Naming them is the point: a reader can
        # tell "not declared" from "declared and empty".
        "unstated": panel.get("unstated", []),
        "permission": None,
        "source_dataset": None,
        "calculation_or_model_version": None,
        "related_entity_ids": [],
        "generated_from": REGISTRY["generated_from"],
    }
