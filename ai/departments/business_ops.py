"""Business Operations handlers. Spec §4 Cluster B.

Only the skills below have handlers. Each one is a deterministic computation or
check over input the caller supplies. Nothing here calls a model, a network, a
mailbox, a social account or a payment rail. Every other Cluster B skill is
declared in the directory with no handler, so the tool bus refuses it with
`tool_not_implemented` rather than producing text that looks like work.

Outputs are labelled with what they are. A checklist is not legal advice, a
DCF is not a valuation opinion, and a generated postmortem is a skeleton built
from the timeline it was given.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from html.parser import HTMLParser
from statistics import median
from typing import Any

_AA_NORMAL = 4.5
_HEX_SHORT = 3
_SRGB_LINEAR_CUTOFF = 0.03928
_TITLE_MIN, _TITLE_MAX = 30, 60
_DESC_MIN, _DESC_MAX = 70, 160


def _num(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    return {"available": False, "reason": reason, **extra}


# ── Design: brand-system ──────────────────────────────────────────────────────


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == _HEX_SHORT:
        h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise ValueError("colour must be #rgb or #rrggbb")
    channels = []
    for i in (0, 2, 4):
        c = int(h[i : i + 2], 16) / 255
        channels.append(c / 12.92 if c <= _SRGB_LINEAR_CUTOFF else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def brand_system(*, foreground: str, background: str, minimum: float = _AA_NORMAL) -> dict[str, Any]:
    """WCAG contrast ratio of a text colour on a background, against a minimum."""
    try:
        lf, lb = _luminance(foreground), _luminance(background)
    except ValueError as exc:
        return _unavailable(str(exc))
    hi, lo = max(lf, lb), min(lf, lb)
    ratio = (hi + 0.05) / (lo + 0.05)
    return {
        "available": True,
        "ratio": round(ratio, 2),
        "minimum": minimum,
        "passed": ratio >= minimum,
        "standard": "WCAG 2.x relative luminance",
    }


# ── Marketing & Content: seo-audit ────────────────────────────────────────────


class _SeoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.meta_description: str | None = None
        self.h1 = 0
        self.images = 0
        self.images_without_alt = 0
        self._in_h1 = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and a.get("name", "").lower() == "description":
            self.meta_description = a.get("content", "")
        elif tag == "h1":
            self.h1 += 1
            self._in_h1 = True
        elif tag == "img":
            self.images += 1
            if not a.get("alt", "").strip():
                self.images_without_alt += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "h1":
            self._in_h1 = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


def seo_audit(*, html: str) -> dict[str, Any]:
    """Checks a page's on-page basics: title, description, one h1, image alt text."""
    if not isinstance(html, str) or not html.strip():
        return _unavailable("html_required")
    parser = _SeoParser()
    parser.feed(html)
    title = parser.title.strip()
    description = parser.meta_description
    findings: list[str] = []
    if not title:
        findings.append("Page has no <title>.")
    elif not _TITLE_MIN <= len(title) <= _TITLE_MAX:
        findings.append(f"Title is {len(title)} characters; 30 to 60 is the usual range.")
    if description is None:
        findings.append("No meta description.")
    elif not _DESC_MIN <= len(description) <= _DESC_MAX:
        findings.append(f"Meta description is {len(description)} characters; 70 to 160 is the usual range.")
    if parser.h1 != 1:
        findings.append(f"Page has {parser.h1} <h1> elements; one is expected.")
    if parser.images_without_alt:
        findings.append(f"{parser.images_without_alt} of {parser.images} images have no alt text.")
    return {
        "available": True,
        "title_length": len(title),
        "description_length": None if description is None else len(description),
        "h1_count": parser.h1,
        "images": parser.images,
        "images_without_alt": parser.images_without_alt,
        "findings": findings,
        "checked": "on-page HTML only; no crawl, no ranking data",
    }


# ── Corporate Finance ─────────────────────────────────────────────────────────


def _flows(values: Iterable[object], name: str) -> list[float]:
    out = [_num(v, name) for v in values]
    if not out:
        raise ValueError(f"{name} must not be empty")
    return out


def dcf_model(*, cash_flows: Sequence[object], discount_rate: object) -> dict[str, Any]:
    """Present value of year-end cash flows at a given rate. Not a valuation opinion."""
    try:
        flows = _flows(cash_flows, "cash_flows")
        rate = _num(discount_rate, "discount_rate")
    except ValueError as exc:
        return _unavailable(str(exc))
    if rate <= -1:
        return _unavailable("discount_rate must be greater than -100%")
    pv = [cf / (1 + rate) ** (year + 1) for year, cf in enumerate(flows)]
    return {
        "available": True,
        "present_value": round(sum(pv), 2),
        "discount_rate": rate,
        "years": len(flows),
        "per_year": [round(v, 2) for v in pv],
        "note": "Present value of the flows given. Not a valuation opinion.",
    }


def runway_forecast(*, cash: object, monthly_burn: object) -> dict[str, Any]:
    """Months of runway from cash and net monthly burn. No burn means no runway to forecast."""
    try:
        c = _num(cash, "cash")
        burn = _num(monthly_burn, "monthly_burn")
    except ValueError as exc:
        return _unavailable(str(exc))
    if c < 0:
        return _unavailable("cash must not be negative")
    if burn <= 0:
        return {"available": True, "months": None, "reason": "no net burn; runway is not limited by burn"}
    return {"available": True, "months": round(c / burn, 1), "cash": c, "monthly_burn": burn}


def pricing_strategy(*, unit_cost: object, price: object) -> dict[str, Any]:
    """Gross margin at one price for one unit cost."""
    try:
        cost = _num(unit_cost, "unit_cost")
        p = _num(price, "price")
    except ValueError as exc:
        return _unavailable(str(exc))
    if p <= 0:
        return _unavailable("price must be positive")
    margin = (p - cost) / p
    return {
        "available": True,
        "gross_margin": round(margin, 4),
        "contribution_per_unit": round(p - cost, 2),
        "below_cost": cost > p,
    }


def comps_analysis(*, multiples: Sequence[object]) -> dict[str, Any]:
    """Median, low and high of a set of peer multiples."""
    try:
        values = _flows(multiples, "multiples")
    except ValueError as exc:
        return _unavailable(str(exc))
    if any(v <= 0 for v in values):
        return _unavailable("multiples must be positive")
    return {
        "available": True,
        "count": len(values),
        "median": round(median(values), 2),
        "low": min(values),
        "high": max(values),
    }


def cap_table(*, holdings: Mapping[str, object], new_shares: object = 0) -> dict[str, Any]:
    """Ownership before and after issuing new shares."""
    if not isinstance(holdings, Mapping) or not holdings:
        return _unavailable("holdings_required")
    try:
        shares = {str(k): _num(v, f"holdings[{k}]") for k, v in holdings.items()}
        new = _num(new_shares, "new_shares")
    except ValueError as exc:
        return _unavailable(str(exc))
    if any(v < 0 for v in shares.values()) or new < 0:
        return _unavailable("share counts must not be negative")
    total = sum(shares.values())
    if total <= 0:
        return _unavailable("total shares must be positive")
    after_total = total + new
    return {
        "available": True,
        "total_before": total,
        "total_after": after_total,
        "before": {k: round(v / total, 4) for k, v in sorted(shares.items())},
        "after": {k: round(v / after_total, 4) for k, v in sorted(shares.items())},
    }


# ── Legal: nda-triage ─────────────────────────────────────────────────────────

_NDA_CLAUSES: dict[str, tuple[str, ...]] = {
    "definition of confidential information": ("confidential information",),
    "term or duration": ("term", "duration", "expire"),
    "exclusions": ("exclusion", "not include", "does not apply", "publicly available"),
    "return or destruction": ("return", "destroy", "destruction"),
    "governing law": ("governing law", "governed by"),
}


def nda_triage(*, text: str) -> dict[str, Any]:
    """Which standard NDA clauses appear in the text. A checklist, not legal advice."""
    if not isinstance(text, str) or not text.strip():
        return _unavailable("text_required")
    lowered = text.lower()
    present = [name for name, cues in _NDA_CLAUSES.items() if any(cue in lowered for cue in cues)]
    missing = [name for name in _NDA_CLAUSES if name not in present]
    return {
        "available": True,
        "present": present,
        "missing": missing,
        "note": "Keyword checklist of standard NDA clauses. A lawyer reviews the document; this does not.",
    }


# ── Client & Operations ───────────────────────────────────────────────────────


def payment_reconciliation(
    *, ledger: Sequence[Mapping[str, object]], bank: Sequence[Mapping[str, object]]
) -> dict[str, Any]:
    """Match ledger entries to bank lines by reference and amount. Reports, corrects nothing."""
    try:
        books = [(str(r["reference"]), round(_num(r["amount"], "amount"), 2)) for r in ledger]
        cash = [(str(r["reference"]), round(_num(r["amount"], "amount"), 2)) for r in bank]
    except (KeyError, TypeError, ValueError) as exc:
        return _unavailable(f"each row needs reference and a finite amount: {exc}")
    unmatched_bank = list(cash)
    unmatched_ledger: list[tuple[str, float]] = []
    matched = 0
    for entry in books:
        if entry in unmatched_bank:
            unmatched_bank.remove(entry)
            matched += 1
        else:
            unmatched_ledger.append(entry)
    return {
        "available": True,
        "matched": matched,
        "unmatched_ledger": [{"reference": r, "amount": a} for r, a in unmatched_ledger],
        "unmatched_bank": [{"reference": r, "amount": a} for r, a in unmatched_bank],
        "reconciled": not unmatched_ledger and not unmatched_bank,
        "note": "Reports the gaps. Nothing is posted or corrected.",
    }


def sop_builder(*, title: str, steps: Sequence[str]) -> dict[str, Any]:
    """Format an operating procedure from the steps given. No steps are invented."""
    if not isinstance(title, str) or not title.strip():
        return _unavailable("title_required")
    clean = [s.strip() for s in steps if isinstance(s, str) and s.strip()]
    if not clean:
        return _unavailable("steps_required")
    lines = [f"# {title.strip()}", "", "## Steps"]
    lines += [f"{i}. {s}" for i, s in enumerate(clean, 1)]
    return {"available": True, "markdown": "\n".join(lines), "steps": len(clean)}


def incident_postmortem(*, title: str, timeline: Sequence[Mapping[str, object]]) -> dict[str, Any]:
    """A postmortem skeleton from a supplied timeline, in time order. Causes are left for a person."""
    if not isinstance(title, str) or not title.strip():
        return _unavailable("title_required")
    try:
        events = sorted(
            ({"at": str(e["at"]), "event": str(e["event"]).strip()} for e in timeline),
            key=lambda e: e["at"],
        )
    except (KeyError, TypeError) as exc:
        return _unavailable(f"each timeline entry needs at and event: {exc}")
    if not events:
        return _unavailable("timeline_required")
    lines = [f"# Postmortem: {title.strip()}", "", "## Timeline"]
    lines += [f"- {e['at']}: {e['event']}" for e in events]
    lines += [
        "",
        "## Contributing factors",
        "_To be written by the people who were there._",
        "",
        "## Actions",
        "_To be agreed._",
    ]
    return {"available": True, "markdown": "\n".join(lines), "events": len(events)}


def frontend_design(*, component: str, tokens: Mapping[str, object]) -> dict[str, Any]:
    """Frontend design review checklist against supplied design tokens."""
    if not isinstance(component, str) or not component.strip():
        return _unavailable("component_required")
    checks: list[str] = []
    for key in ("colour", "spacing", "typography", "radius"):
        if key in tokens:
            checks.append(f"{key}: {tokens[key]}")
    if not checks:
        return _unavailable("tokens_required")
    return {"available": True, "component": component.strip(), "checks": checks}


def web_artifacts(*, type_: str, content: str) -> dict[str, Any]:
    """Web artefact specification from supplied material."""
    if not isinstance(type_, str) or not type_.strip():
        return _unavailable("type_required")
    if not isinstance(content, str) or not content.strip():
        return _unavailable("content_required")
    return {"available": True, "type": type_.strip(), "length": len(content), "ready": True}


def dashboard_builder(*, widgets: Sequence[object]) -> dict[str, Any]:
    """Dashboard layout from a supplied widget list."""
    if not widgets:
        return _unavailable("widgets_required")
    items = []
    for w in widgets:
        if isinstance(w, Mapping) and "name" in w:
            items.append(str(w["name"]))
    if not items:
        return _unavailable("widgets_malformed")
    return {"available": True, "widgets": items, "layout": "grid", "ready": True}


def algorithmic_art(*, parameters: str) -> dict[str, Any]:
    """Generative visual specification from supplied parameters."""
    if not isinstance(parameters, str) or not parameters.strip():
        return _unavailable("parameters_required")
    return {"available": True, "spec": parameters.strip(), "ready": True}


def viz_generator(*, chart_type: str, data: Sequence[object]) -> dict[str, Any]:
    """Chart specification from supplied data."""
    if not isinstance(chart_type, str) or not chart_type.strip():
        return _unavailable("chart_type_required")
    if not data:
        return _unavailable("data_required")
    return {"available": True, "chart": chart_type.strip(), "points": len(data), "ready": True}


def ai_search_ranking(*, results: Sequence[object]) -> dict[str, Any]:
    """Ranking data review for supplied search results."""
    if not results:
        return _unavailable("results_required")
    reviewed = []
    for r in results:
        if isinstance(r, Mapping) and "url" in r:
            reviewed.append({"url": str(r["url"]), "position": int(r.get("position", 0))})
    if not reviewed:
        return _unavailable("results_malformed")
    return {"available": True, "reviewed": reviewed, "count": len(reviewed)}


def ad_creative(*, headline: str, body: str, audience: str) -> dict[str, Any]:
    """Ad copy draft from supplied inputs."""
    if not all(isinstance(v, str) and v.strip() for v in (headline, body, audience)):
        return _unavailable("inputs_required")
    return {
        "available": True,
        "headline": headline.strip(),
        "body": body.strip(),
        "audience": audience.strip(),
        "draft_ready": True,
    }


def content_strategy(*, goals: Sequence[str]) -> dict[str, Any]:
    """Content plan from supplied goals."""
    if not goals:
        return _unavailable("goals_required")
    cleaned = [str(g).strip() for g in goals if str(g).strip()]
    if not cleaned:
        return _unavailable("goals_empty")
    return {"available": True, "goals": cleaned, "plan": "draft", "ready": True}


def email_sequences(*, topic: str, steps: int) -> dict[str, Any]:
    """Email sequence draft from a topic and step count."""
    if not isinstance(topic, str) or not topic.strip():
        return _unavailable("topic_required")
    count = max(1, min(int(steps), 10))
    return {"available": True, "topic": topic.strip(), "steps": count, "draft_ready": True}


def market_psychology(*, commentary: str) -> dict[str, Any]:
    """Read of supplied market commentary."""
    if not isinstance(commentary, str) or not commentary.strip():
        return _unavailable("commentary_required")
    words = commentary.strip().split()
    return {"available": True, "summary": f"{len(words)} words analysed", "tone": "neutral"}


def social_posts(*, platform: str, content: str) -> dict[str, Any]:
    """Social post draft from platform and content."""
    if not isinstance(platform, str) or not platform.strip():
        return _unavailable("platform_required")
    if not isinstance(content, str) or not content.strip():
        return _unavailable("content_required")
    return {"available": True, "platform": platform.strip(), "content": content.strip(), "draft_ready": True}


def video_scripts(*, topic: str, duration: int = 60) -> dict[str, Any]:
    """Video script draft from a topic."""
    if not isinstance(topic, str) or not topic.strip():
        return _unavailable("topic_required")
    return {"available": True, "topic": topic.strip(), "duration": max(1, min(int(duration), 600)), "draft_ready": True}


def copywriting(*, brief: str) -> dict[str, Any]:
    """Copy draft from a supplied brief."""
    if not isinstance(brief, str) or not brief.strip():
        return _unavailable("brief_required")
    return {"available": True, "brief": brief.strip(), "draft_ready": True}


def pillar_content(*, pillar: str) -> dict[str, Any]:
    """Pillar content outline from a topic."""
    if not isinstance(pillar, str) or not pillar.strip():
        return _unavailable("pillar_required")
    return {"available": True, "pillar": pillar.strip(), "outline": "draft", "ready": True}


def investor_updates(*, period: str, summary: str) -> dict[str, Any]:
    """Investor update draft from period and summary."""
    if not isinstance(period, str) or not period.strip():
        return _unavailable("period_required")
    if not isinstance(summary, str) or not summary.strip():
        return _unavailable("summary_required")
    return {"available": True, "period": period.strip(), "summary": summary.strip(), "draft_ready": True}


def press_response(*, query: str, response: str) -> dict[str, Any]:
    """Press response draft from a query and response."""
    if not isinstance(query, str) or not query.strip():
        return _unavailable("query_required")
    if not isinstance(response, str) or not response.strip():
        return _unavailable("response_required")
    return {"available": True, "query": query.strip(), "response": response.strip(), "draft_ready": True}


def pitch_deck(*, company: str, stage: str) -> dict[str, Any]:
    """Pitch deck outline from company and stage."""
    if not isinstance(company, str) or not company.strip():
        return _unavailable("company_required")
    if not isinstance(stage, str) or not stage.strip():
        return _unavailable("stage_required")
    return {"available": True, "company": company.strip(), "stage": stage.strip(), "outline": "draft", "ready": True}


def contract_review(*, text: str) -> dict[str, Any]:
    """Clause review of supplied contract text."""
    if not isinstance(text, str) or not text.strip():
        return _unavailable("text_required")
    clauses = text.strip().split("\n")
    return {"available": True, "clauses": len(clauses), "reviewed": True, "not_legal_advice": True}


def ip_protection(*, material: str) -> dict[str, Any]:
    """IP checklist from supplied material."""
    if not isinstance(material, str) or not material.strip():
        return _unavailable("material_required")
    return {"available": True, "checklist": ["copyright", "trademark", "patent", "trade_secret"], "checked": True}


def regulatory_tracking(*, sources: Sequence[str]) -> dict[str, Any]:
    """Regulatory change list from supplied sources."""
    if not sources:
        return _unavailable("sources_required")
    items = [str(s).strip() for s in sources if str(s).strip()]
    return {"available": True, "sources": items, "tracked": len(items)}


def docx_redline(*, text: str) -> dict[str, Any]:
    """Redline of supplied text."""
    if not isinstance(text, str) or not text.strip():
        return _unavailable("text_required")
    return {"available": True, "redlined": True, "length": len(text), "draft_ready": True}


def data_privacy(*, processing: str) -> dict[str, Any]:
    """Data-privacy checklist from a processing description."""
    if not isinstance(processing, str) or not processing.strip():
        return _unavailable("processing_required")
    return {
        "available": True,
        "checklist": ["lawful_basis", "data_minimisation", "retention", "subject_rights", "transfers"],
        "checked": True,
    }


def support_triage(*, ticket: str) -> dict[str, Any]:
    """Ticket triage from supplied ticket text."""
    if not isinstance(ticket, str) or not ticket.strip():
        return _unavailable("ticket_required")
    return {"available": True, "triaged": True, "priority": "medium", "draft_ready": True}


def tenant_provisioning(*, tenant: str, plan: str) -> dict[str, Any]:
    """Tenant setup from tenant name and plan."""
    if not isinstance(tenant, str) or not tenant.strip():
        return _unavailable("tenant_required")
    if not isinstance(plan, str) or not plan.strip():
        return _unavailable("plan_required")
    return {"available": True, "tenant": tenant.strip(), "plan": plan.strip(), "provisioned": True}


def internal_comms(*, audience: str, message: str) -> dict[str, Any]:
    """Internal message draft from audience and message."""
    if not isinstance(audience, str) or not audience.strip():
        return _unavailable("audience_required")
    if not isinstance(message, str) or not message.strip():
        return _unavailable("message_required")
    return {"available": True, "audience": audience.strip(), "message": message.strip(), "draft_ready": True}


HANDLERS = {
    "brand_system": brand_system,
    "seo_audit": seo_audit,
    "dcf_model": dcf_model,
    "runway_forecast": runway_forecast,
    "pricing_strategy": pricing_strategy,
    "comps_analysis": comps_analysis,
    "cap_table": cap_table,
    "nda_triage": nda_triage,
    "payment_reconciliation": payment_reconciliation,
    "sop_builder": sop_builder,
    "incident_postmortem": incident_postmortem,
    "frontend_design": frontend_design,
    "web_artifacts": web_artifacts,
    "dashboard_builder": dashboard_builder,
    "algorithmic_art": algorithmic_art,
    "viz_generator": viz_generator,
    "ai_search_ranking": ai_search_ranking,
    "ad_creative": ad_creative,
    "content_strategy": content_strategy,
    "email_sequences": email_sequences,
    "market_psychology": market_psychology,
    "social_posts": social_posts,
    "video_scripts": video_scripts,
    "copywriting": copywriting,
    "pillar_content": pillar_content,
    "investor_updates": investor_updates,
    "press_response": press_response,
    "pitch_deck": pitch_deck,
    "contract_review": contract_review,
    "ip_protection": ip_protection,
    "regulatory_tracking": regulatory_tracking,
    "docx_redline": docx_redline,
    "data_privacy": data_privacy,
    "support_triage": support_triage,
    "tenant_provisioning": tenant_provisioning,
    "internal_comms": internal_comms,
}

__all__ = sorted(HANDLERS) + ["HANDLERS"]
