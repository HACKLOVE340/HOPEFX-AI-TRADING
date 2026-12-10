# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The versioned UI description (``ui/1.0``) and its component registry.

A descriptor says WHICH approved component to draw, WITH WHAT validated data,
WHERE (presentation), FROM WHICH source (provenance) and WHAT the user may do
next (a closed enum of action ids). It never carries HTML, JavaScript, CSS, a
URL the model wrote, an HTTP method or a request body.

The server builds descriptors from validated tool results
(``ai/generative_ui/builders.py``); the model never writes one. The browser
validates every descriptor again against ``frontend/src/components/chat/core/
genui/registry.ts`` and renders a plain fallback for anything it refuses.

Every model here is ``extra="forbid"``: an unknown key is a refusal, not a
field silently ignored, so a descriptor carrying ``url`` or ``method`` fails.
"""

from __future__ import annotations

from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION: Literal["1.0"] = "1.0"
_QUERY_VALUE_MAX = 40


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False, str_max_length=4000)


# ── the catalogue (owner spec §5, GUI-001..015) ─────────────────────────────


class ComponentId(StrEnum):
    METRIC_CARD = "metric_card"  # GUI-001
    DATA_TABLE = "data_table"  # GUI-002
    CHART_PANEL = "chart_panel"  # GUI-003
    INTERACTIVE_FORM = "interactive_form"  # GUI-004
    CONFIRMATION_CARD = "confirmation_card"  # GUI-005
    STATUS_PANEL = "status_panel"  # GUI-006
    PROGRESS_PANEL = "progress_panel"  # GUI-007
    ARCHITECTURE_VIEWER = "architecture_viewer"  # GUI-008
    COMPARISON_PANEL = "comparison_panel"  # GUI-009
    DIAGNOSTIC_PANEL = "diagnostic_panel"  # GUI-010
    NOTIFICATION_PANEL = "notification_panel"  # GUI-011
    FULLSCREEN_WORKSPACE = "fullscreen_workspace"  # GUI-012
    FLOATING_WORKSPACE = "floating_workspace"  # GUI-013
    CONVERSATION_CAROUSEL = "conversation_carousel"  # GUI-014
    REPORT_VIEWER = "report_viewer"  # GUI-015


CATALOGUE: dict[ComponentId, str] = {
    ComponentId.METRIC_CARD: "GUI-001",
    ComponentId.DATA_TABLE: "GUI-002",
    ComponentId.CHART_PANEL: "GUI-003",
    ComponentId.INTERACTIVE_FORM: "GUI-004",
    ComponentId.CONFIRMATION_CARD: "GUI-005",
    ComponentId.STATUS_PANEL: "GUI-006",
    ComponentId.PROGRESS_PANEL: "GUI-007",
    ComponentId.ARCHITECTURE_VIEWER: "GUI-008",
    ComponentId.COMPARISON_PANEL: "GUI-009",
    ComponentId.DIAGNOSTIC_PANEL: "GUI-010",
    ComponentId.NOTIFICATION_PANEL: "GUI-011",
    ComponentId.FULLSCREEN_WORKSPACE: "GUI-012",
    ComponentId.FLOATING_WORKSPACE: "GUI-013",
    ComponentId.CONVERSATION_CAROUSEL: "GUI-014",
    ComponentId.REPORT_VIEWER: "GUI-015",
}


class Presentation(StrEnum):
    INLINE = "inline"
    CAROUSEL = "carousel"
    FULLSCREEN = "fullscreen"
    FLOATING = "floating"


class CardState(StrEnum):
    READY = "ready"
    EMPTY = "empty"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class ActionId(StrEnum):
    """Every action a descriptor may offer. Each maps to ONE fixed client handler.

    None of them places, changes or cancels an order or position, moves money,
    changes a risk limit, the kill switch, a staleness or drift check, promotes
    a model or touches live trading. ``tests/unit/test_generative_ui_contract.py``
    pins this set; widening it is a reviewed change.
    """

    OPEN_DRILLDOWN = "open_drilldown"  # navigate to a catalogued page
    RERUN_TOOL = "rerun_tool"  # the same read-only tool, new allowed params
    OPEN_FULLSCREEN = "open_fullscreen"
    OPEN_FLOATING = "open_floating"
    PIN_TO_WORKSPACE = "pin_to_workspace"
    COPY_VALUES = "copy_values"
    # Operations: rendered only inside a ConfirmationCard, and run only through
    # the approval flow in ``ai/generative_ui/operations.py`` against an
    # existing route with its own auth and gates.
    REQUEST_OPERATION = "request_operation"


class Tone(StrEnum):
    NEUTRAL = "neutral"
    GAIN = "gain"
    LOSS = "loss"
    WARN = "warn"


ValueFormat = Literal["number", "integer", "percent", "currency", "text", "bool", "duration_s", "datetime"]

Scalar = str | int | float | bool | None


# ── shared parts ────────────────────────────────────────────────────────────


class Provenance(Strict):
    """Where every figure on a card came from, and when."""

    tool: str = Field(max_length=80)
    endpoint: str | None = Field(default=None, max_length=200)
    status: int | None = None
    #: When the platform read it (the server's clock at tool time).
    read_at: str = Field(max_length=40)
    #: The data's own timestamp (the last bar, the status check), if it has one.
    as_of: str | None = Field(default=None, max_length=40)
    stale: bool | None = None
    note: str | None = Field(default=None, max_length=400)

    @field_validator("endpoint")
    @classmethod
    def _path_only(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("/api/"):
            raise ValueError("an endpoint is a platform API path, never an external URL")
        return value


class Drilldown(Strict):
    """A link to the page that holds the detail. Only catalogued routes (``platform_pages.json``)."""

    route: str = Field(max_length=120)
    label: str = Field(max_length=80)
    query: dict[str, str] = Field(default_factory=dict)

    @field_validator("route")
    @classmethod
    def _catalogued(cls, value: str) -> str:
        from ai.generative_ui.routes import is_catalogued

        if not is_catalogued(value):
            raise ValueError(f"not a catalogued page: {value!r}")
        return value

    @field_validator("query")
    @classmethod
    def _safe_query(cls, value: dict[str, str]) -> dict[str, str]:
        for key, item in value.items():
            if not key.isidentifier() or len(item) > _QUERY_VALUE_MAX or any(c in item for c in "<>\"'`/\\:"):
                raise ValueError("drill-down query values are short plain tokens")
        return value


class Action(Strict):
    id: ActionId
    label: str = Field(max_length=60)
    #: Only for RERUN_TOOL (the tool's own declared params) and REQUEST_OPERATION (an operation id).
    params: dict[str, Scalar] = Field(default_factory=dict)
    #: Rendered but not usable, with the reason (owner directive: say why, never hide).
    disabled_reason: str | None = Field(default=None, max_length=300)


class Permissions(Strict):
    read_only: bool = True
    #: The lowest role that may see this descriptor. The data route's own gate
    #: already applied (the tool called it as the user); this is the second check.
    min_role: Literal["starter", "trader", "professional", "admin", "superadmin"] = "starter"


class Metric(Strict):
    key: str = Field(max_length=60)
    label: str = Field(max_length=80)
    #: A number from the source, or None: "Unavailable", never 0.
    value: float | int | None = None
    text: str | None = Field(default=None, max_length=200)
    format: ValueFormat = "number"
    unit: str | None = Field(default=None, max_length=12)
    tone: Tone = Tone.NEUTRAL
    #: Why the value is missing, shown in its place.
    unavailable_reason: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _finite(self) -> Metric:
        import math

        if isinstance(self.value, float) and not math.isfinite(self.value):
            raise ValueError("a metric value must be finite; missing is None with a reason")
        return self


# ── component props ─────────────────────────────────────────────────────────


class MetricCardProps(Strict):
    metrics: list[Metric] = Field(min_length=1, max_length=16)
    note: str | None = Field(default=None, max_length=400)


class StatusItem(Strict):
    name: str = Field(max_length=80)
    state: Literal["operational", "degraded", "down", "unknown", "maintenance"]
    detail: str | None = Field(default=None, max_length=300)
    latency_ms: float | None = None


class StatusPanelProps(Strict):
    overall: Literal["operational", "degraded", "down", "unknown", "maintenance"]
    headline: str = Field(max_length=200)
    components: list[StatusItem] = Field(default_factory=list, max_length=60)
    metrics: list[Metric] = Field(default_factory=list, max_length=12)
    messages: list[str] = Field(default_factory=list, max_length=20)


class Candle(Strict):
    t: int  # unix seconds, UTC
    o: float
    h: float
    l: float
    c: float


class Point(Strict):
    t: int
    v: float


class Series(Strict):
    id: str = Field(max_length=40)
    label: str = Field(max_length=80)
    kind: Literal["candlestick", "line", "area", "histogram"]
    candles: list[Candle] = Field(default_factory=list, max_length=2000)
    points: list[Point] = Field(default_factory=list, max_length=5000)

    @model_validator(mode="after")
    def _ordered(self) -> Series:
        times = [c.t for c in self.candles] if self.kind == "candlestick" else [p.t for p in self.points]
        if self.kind == "candlestick" and self.points:
            raise ValueError("a candlestick series carries candles only")
        if self.kind != "candlestick" and self.candles:
            raise ValueError("a line/area/histogram series carries points only")
        if any(b <= a for a, b in pairwise(times)):
            raise ValueError("series times must be strictly increasing (lightweight-charts refuses otherwise)")
        return self


class ChartControls(Strict):
    """Read-only re-selection: each choice re-runs the SAME tool with that value."""

    timeframes: list[str] = Field(default_factory=list, max_length=8)
    symbols: list[str] = Field(default_factory=list, max_length=12)
    selected_timeframe: str | None = Field(default=None, max_length=8)
    selected_symbol: str | None = Field(default=None, max_length=12)


class ChartPanelProps(Strict):
    series: list[Series] = Field(min_length=1, max_length=6)
    symbol: str | None = Field(default=None, max_length=12)
    timeframe: str | None = Field(default=None, max_length=8)
    controls: ChartControls | None = None
    summary: list[Metric] = Field(default_factory=list, max_length=8)
    warnings: list[str] = Field(default_factory=list, max_length=8)
    #: True only when the data is labelled synthetic at its source (tests, demos).
    synthetic: bool = False


class Column(Strict):
    key: str = Field(max_length=60)
    label: str = Field(max_length=80)
    format: ValueFormat = "text"
    sortable: bool = True


class DataTableProps(Strict):
    columns: list[Column] = Field(min_length=1, max_length=16)
    rows: list[dict[str, Scalar]] = Field(default_factory=list, max_length=500)
    filterable: bool = True
    total: int | None = None
    empty_text: str = Field(default="Nothing to show.", max_length=200)

    @model_validator(mode="after")
    def _known_keys(self) -> DataTableProps:
        keys = {c.key for c in self.columns}
        for row in self.rows:
            unknown = set(row) - keys
            if unknown:
                raise ValueError(f"row keys not declared as columns: {sorted(unknown)}")
        return self


class Citation(Strict):
    label: str = Field(max_length=200)
    ref: str = Field(max_length=300)
    as_of: str | None = Field(default=None, max_length=40)


class ReportSection(Strict):
    heading: str = Field(max_length=200)
    body: str = Field(max_length=4000)
    citations: list[Citation] = Field(default_factory=list, max_length=12)


class ReportViewerProps(Strict):
    sections: list[ReportSection] = Field(min_length=1, max_length=20)
    scope: str | None = Field(default=None, max_length=120)


class Notification(Strict):
    level: Literal["info", "warning", "critical"]
    title: str = Field(max_length=200)
    body: str | None = Field(default=None, max_length=1000)
    at: str | None = Field(default=None, max_length=40)


class NotificationPanelProps(Strict):
    items: list[Notification] = Field(default_factory=list, max_length=50)
    empty_text: str = Field(default="No notifications.", max_length=200)


class ComparisonItem(Strict):
    label: str = Field(max_length=120)
    metrics: list[Metric] = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=400)


class ComparisonPanelProps(Strict):
    items: list[ComparisonItem] = Field(min_length=2, max_length=6)
    #: Facts the comparison could not include, each with its reason (spec §6 C).
    unavailable: list[str] = Field(default_factory=list, max_length=20)


class Finding(Strict):
    #: measured = read from a named source; hypothesis = an inference, labelled.
    kind: Literal["measured", "hypothesis"]
    text: str = Field(max_length=600)
    evidence: str | None = Field(default=None, max_length=300)


class DiagnosticPanelProps(Strict):
    findings: list[Finding] = Field(min_length=1, max_length=30)
    metrics: list[Metric] = Field(default_factory=list, max_length=16)
    next_steps: list[str] = Field(default_factory=list, max_length=10)


class ProgressPanelProps(Strict):
    """A job's REAL state. Steps are the source's own strings; no percentage."""

    source: Literal["admin_jobs", "ai_jobs"]
    job: str = Field(max_length=60)
    run_id: str = Field(max_length=80)
    status: Literal[
        "queued", "running", "succeeded", "failed", "cancelled", "timed_out", "interrupted", "outcome_unknown"
    ]
    steps: list[str] = Field(default_factory=list, max_length=200)
    started_at: str | None = Field(default=None, max_length=40)
    finished_at: str | None = Field(default=None, max_length=40)
    durable: bool
    durability_note: str | None = Field(default=None, max_length=300)


class GraphNode(Strict):
    id: str = Field(max_length=60)
    label: str = Field(max_length=80)
    group: str | None = Field(default=None, max_length=40)
    state: Literal["operational", "degraded", "down", "unknown", "maintenance"] | None = None


class GraphEdge(Strict):
    source: str = Field(max_length=60)
    target: str = Field(max_length=60)
    label: str | None = Field(default=None, max_length=60)


class ArchitectureViewerProps(Strict):
    nodes: list[GraphNode] = Field(min_length=1, max_length=80)
    edges: list[GraphEdge] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _edges_known(self) -> ArchitectureViewerProps:
        ids = {n.id for n in self.nodes}
        for edge in self.edges:
            if edge.source not in ids or edge.target not in ids:
                raise ValueError("an edge names an unknown node")
        return self


class FormField(Strict):
    name: str = Field(max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(max_length=80)
    kind: Literal["select", "radio", "checkbox", "number", "text", "date"]
    options: list[str] = Field(default_factory=list, max_length=30)
    value: Scalar = None
    required: bool = False
    min: float | None = None
    max: float | None = None


class InteractiveFormProps(Strict):
    fields: list[FormField] = Field(min_length=1, max_length=12)
    #: What submitting does: re-run a read-only tool, or ask for an operation's confirmation.
    submit: Action


class ConfirmationCardProps(Strict):
    """ "What I am about to do" (directive 15): the exact operation, its parameters and effect."""

    operation: str = Field(max_length=60)
    summary: str = Field(max_length=300)
    params: dict[str, Scalar] = Field(default_factory=dict)
    expected_effect: str = Field(max_length=600)
    #: The approval binds THIS digest; any changed parameter is a different operation.
    digest: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    expires_at: str = Field(max_length=40)
    requires_step_up: bool = True
    gate: str = Field(max_length=300)
    #: Set when the operation can never be run from here; then nothing is actionable.
    unavailable_reason: str | None = Field(default=None, max_length=400)
    real_control: Drilldown | None = None


class _Container(Strict):
    """GUI-012/013/014: hold child descriptors (never another container)."""

    children: list[UIDescriptor] = Field(min_length=1, max_length=8)
    workspace_id: str | None = Field(default=None, max_length=60)

    @field_validator("children")
    @classmethod
    def _no_nesting(cls, value: list[UIDescriptor]) -> list[UIDescriptor]:
        for child in value:
            if child.component in CONTAINERS:
                raise ValueError("containers do not nest")
        return value


class FullscreenWorkspaceProps(_Container):
    pass


class FloatingWorkspaceProps(_Container):
    pass


class ConversationCarouselProps(_Container):
    children: list[UIDescriptor] = Field(min_length=2, max_length=8)


PROPS: dict[ComponentId, type[Strict]] = {
    ComponentId.METRIC_CARD: MetricCardProps,
    ComponentId.DATA_TABLE: DataTableProps,
    ComponentId.CHART_PANEL: ChartPanelProps,
    ComponentId.INTERACTIVE_FORM: InteractiveFormProps,
    ComponentId.CONFIRMATION_CARD: ConfirmationCardProps,
    ComponentId.STATUS_PANEL: StatusPanelProps,
    ComponentId.PROGRESS_PANEL: ProgressPanelProps,
    ComponentId.ARCHITECTURE_VIEWER: ArchitectureViewerProps,
    ComponentId.COMPARISON_PANEL: ComparisonPanelProps,
    ComponentId.DIAGNOSTIC_PANEL: DiagnosticPanelProps,
    ComponentId.NOTIFICATION_PANEL: NotificationPanelProps,
    ComponentId.FULLSCREEN_WORKSPACE: FullscreenWorkspaceProps,
    ComponentId.FLOATING_WORKSPACE: FloatingWorkspaceProps,
    ComponentId.CONVERSATION_CAROUSEL: ConversationCarouselProps,
    ComponentId.REPORT_VIEWER: ReportViewerProps,
}

CONTAINERS = frozenset(
    {ComponentId.FULLSCREEN_WORKSPACE, ComponentId.FLOATING_WORKSPACE, ComponentId.CONVERSATION_CAROUSEL}
)


class UIDescriptor(Strict):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    id: str = Field(max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    component: ComponentId
    presentation: Presentation = Presentation.INLINE
    title: str = Field(max_length=160)
    state: CardState = CardState.READY
    state_reason: str | None = Field(default=None, max_length=400)
    provenance: Provenance | None = None
    props: dict[str, Any]
    actions: list[Action] = Field(default_factory=list, max_length=8)
    drilldown: Drilldown | None = None
    permissions: Permissions = Field(default_factory=Permissions)

    @model_validator(mode="after")
    def _typed_props(self) -> UIDescriptor:
        model = PROPS[self.component]
        # Validate and normalise; an invalid prop fails the whole descriptor.
        self.props = model.model_validate(self.props).model_dump(mode="json")
        if self.component not in CONTAINERS and self.provenance is None:
            raise ValueError("every data component names its source (provenance)")
        if self.state in (CardState.UNAVAILABLE,) and not self.state_reason:
            raise ValueError("an unavailable card says why")
        operation_hosts = (ComponentId.CONFIRMATION_CARD, ComponentId.INTERACTIVE_FORM)
        for action in self.actions:
            if action.id is ActionId.REQUEST_OPERATION and self.component not in operation_hosts:
                raise ValueError("an operation is offered only through a confirmation card or form")
        return self


Descriptor = Annotated[UIDescriptor, Field()]

_ContainerRebuild = (_Container, FullscreenWorkspaceProps, FloatingWorkspaceProps, ConversationCarouselProps)
for _model in _ContainerRebuild:
    _model.model_rebuild()


def json_schema() -> dict[str, Any]:
    """The published JSON Schema of ``ui/1.0`` (the envelope; props are per component)."""
    return {
        "envelope": UIDescriptor.model_json_schema(),
        "props": {cid.value: model.model_json_schema() for cid, model in PROPS.items()},
    }


__all__ = [
    "CATALOGUE",
    "CONTAINERS",
    "PROPS",
    "SCHEMA_VERSION",
    "Action",
    "ActionId",
    "CardState",
    "ComponentId",
    "Drilldown",
    "Metric",
    "Permissions",
    "Presentation",
    "Provenance",
    "Tone",
    "UIDescriptor",
    "json_schema",
]
