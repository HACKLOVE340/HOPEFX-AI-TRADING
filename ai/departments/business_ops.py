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
}

__all__ = sorted(HANDLERS) + ["HANDLERS"]
