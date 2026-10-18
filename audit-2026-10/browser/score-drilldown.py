#!/usr/bin/env python3
"""Score a drilldown artifact without moving the goalposts.

The operating-page test asks one question per click: **did the result appear on that page, or did the
browser leave it?** That is the audit's own criterion and this script does not change it. What it adds
is the distinction a reader of the numbers needs to judge the repair:

  * ``away_undeclared``   — the click left the page and the control did not say it would. This is F-35.
  * ``away_declared``     — the click left the page through a control that *names* its destination:
    the figures' ``figure-door-link`` (kept so nothing that was reachable before became unreachable),
    or any control whose own accessible name is the destination (``Leaderboard`` →
    ``/leaderboard``, ``Trade`` → ``/trade``). Navigation is what it says it does.
  * ``already_in_state``  — stayed, changed nothing, and the control was *already* in the state the
    click asks for (a selected range chip re-pressed). Its own bucket, so ``dead`` keeps meaning
    "a control that could have acted on this page and did not".
  * ``in_place_answer``   — stayed, and something on the page changed.
  * ``dead``              — stayed, and nothing changed: a control that does nothing at all.

Both artifacts are scored by the same rule, so a before/after comparison is apples to apples. The raw
counts are printed too — a reader who rejects the distinction can still read the column the audit
always published.

Two readings of "something changed" are printed side by side, because the difference between them is
itself a measurement defect the reader has to be able to see:

  * **whole page** (headline) — text, a table row, a dialog, a canvas, or the clicked control's own
    reported state (``aria-pressed`` / ``aria-selected`` / ``aria-checked`` / ``data-state``) changed.
    A range switch that re-plots a chart leaves no text, no row and no new canvas; its only
    document-level trace is ``aria-pressed``. Counting it as dead was the instrument's blind spot,
    not the page's fault (`pixel-probe.mjs` measured the blind spot directly: every sampled region
    animates on its own, so a screenshot cannot decide this, but the control's own state can).
  * **text only** — the audit's original reading, unchanged: ``text_changed`` and nothing else.

Usage::

    python audit-2026-10/browser/score-drilldown.py <artifact.json> [more.json ...]

Exit code is always 0: this is a reading, not a gate.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

#: The class the in-place repair gives a figure's kept destination link. A click through one of
#: these says where it goes (accessible name "… — open <what the page answers>") and draws the
#: outward arrow, so it is navigation rather than a control that failed to act.
DECLARED_DOOR_CLASS = "figure-door-link"

BUCKETS = (
    "away_undeclared",
    "away_declared_class",
    "away_declared_name",
    "filtered_in_place",
    "already_in_state",
    "in_place_answer",
    "dead",
)


def _path_only(value: object) -> str:
    """The page, without the query string.

    A filter chip that writes ``?symbol=XAGUSD`` onto its own route has not left the page: the
    operator is looking at the same page with one more condition applied, and the result is right
    there. The census stores the whole ``pathname+search``, so the query has to be removed before
    the comparison or every in-place filter is scored as a departure.
    """
    return str(value or "").split("?")[0].rstrip("/")


def _slug(path: str | None) -> str:
    raw = (path or "").split("?")[0].rstrip("/")
    return raw.rsplit("/", 1)[-1].lower()


def _named_door(click: dict) -> bool:
    """A control whose own accessible name is where it goes.

    ``Leaderboard`` → ``/leaderboard``, ``AI Core`` → ``/ai-core``, ``Risk Calc`` →
    ``/risk-calculator`` and ``KYC`` → ``/kyc`` are declared doors: the label is the destination,
    so the operator knows the click changes page. The rule is uniform across anchors and buttons,
    because the standard is about what the control SAYS, not about how it is implemented. It is
    deliberately narrow:

    * the whole destination segment ("ai core", "kyc") appearing in the label declares it;
    * otherwise the segment's longest word (at least four characters) must be a prefix of a label
      word, or a label word of at least four characters must be a prefix of it — ``Patterns``
      names ``/pattern-detector``, ``A/B Test`` names ``/ab-testing``;
    * an action label ("View", "Upgrade", "TRADES RECORDED") never declares: it names an
      action, not the place the click goes;
    * the app root ``/`` is the one destination with no segment, so it is declared when the
      label itself says "home" or "landing" (a brand logo's announced name). "HOPEFX" alone
      does not declare it.
    """
    label = re.sub(r"\s+", " ", str(click.get("clicked_label") or "")).strip().lower()
    # A link that opens another site has no internal route to name. The honest
    # declaration is the verb: "… — opens Google Play" says the click leaves.
    if click.get("opens_new_tab") is True and click.get("absolute_href"):
        return "opens" in [w for w in re.split(r"[^a-z0-9]+", label) if w]
    to_path = str(click.get("to_path") or "")
    if not label or len(label) > 60:
        return False
    label_words = [w for w in re.split(r"[^a-z0-9]+", label) if w]
    # The app root is the public landing page. A brand logo whose announced name
    # says "home" declares that destination; "HOPEFX" alone does not. The rule is
    # written here rather than guessed at the element so the reading is auditable.
    if to_path.split("?")[0].rstrip("/") == "":
        return "home" in label_words or "landing" in label_words
    segment = _slug(to_path)
    if len(segment) < 3:
        return False
    spaced = segment.replace("-", " ")
    if spaced in label:
        return True
    if segment in label_words:
        return True
    stems = [w for w in re.split(r"[^a-z0-9]+", segment) if len(w) >= 4]
    if not stems:
        return False
    for stem in stems:
        for word in label_words:
            if word.startswith(stem):
                return True
            if len(word) >= 4 and stem.startswith(word):
                return True
    return False


def _answered(click: dict) -> bool:
    """Whole-page reading: did anything on this page change?"""
    if click.get("text_changed"):
        return True
    if click.get("toggle_changed") is True:
        return True
    # A control that fills a field has done something the reader can see. The
    # value of an input is not part of textContent, so before this the example
    # prompts on /ai-strategy measured as four dead buttons.
    if click.get("fields_changed") is True:
        return True
    for key in ("rows_delta", "dialogs_delta", "canvases_delta"):
        value = click.get(key)
        if isinstance(value, (int, float)) and value != 0:
            return True
    return False


def _departed(click: dict, page: dict) -> bool:
    """Did the click leave the page being measured, as opposed to re-filtering it?

    Compared against the page's own baseline path, not against ``entered_from``: the probe
    captures that BEFORE restoring a page it left on the previous click, so on a restored click
    it names the previous page and the click after the restore looks like a departure from
    somewhere it was never made.
    """
    # A `target=_blank` link to another site left the application even though the
    # measured tab never moved. Counted as a departure, and declared only when its
    # name says where it goes — the same rule as any other door.
    if click.get("opens_new_tab") is True and click.get("absolute_href"):
        return True
    if click.get("left_page") is not True:
        return False
    baseline = (page.get("baseline") or {}).get("path")
    if not baseline:
        return _path_only(click.get("to_path")) != _path_only(click.get("entered_from"))
    return _path_only(click.get("to_path")) != _path_only(baseline)


def classify(click: dict, page: dict | None = None) -> str:
    if _departed(click, page or {}):
        if DECLARED_DOOR_CLASS in str(click.get("clicked_cls") or ""):
            return "away_declared_class"
        return "away_declared_name" if _named_door(click) else "away_undeclared"
    if click.get("left_page") is True and not _answered(click):
        return "filtered_in_place"
    # The control was already in the state the click asks for: pressing it again
    # is not supposed to change anything. Kept as its own column so the dead
    # count still means "a control that could have acted and did not".
    if click.get("already_in_state") is True and not _answered(click):
        return "already_in_state"
    return "in_place_answer" if _answered(click) else "dead"


def classify_text_only(click: dict, page: dict | None = None) -> str:
    if _departed(click, page or {}):
        return classify(click, page)
    return "in_place_answer" if click.get("text_changed") else "dead"


def score(path: Path) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    pages = document.get("pages") or []
    totals = dict.fromkeys(BUCKETS, 0)
    strict = dict.fromkeys(BUCKETS, 0)
    per_page: list[tuple[str, dict]] = []
    for page in pages:
        counts = dict.fromkeys(BUCKETS, 0)
        for click in page.get("clicks") or []:
            if not isinstance(click, dict):
                continue
            counts[classify(click, page)] += 1
            strict[classify_text_only(click, page)] += 1
        for key, value in counts.items():
            totals[key] += value
        per_page.append((str(page.get("route")), counts))
    return {
        "source": str(path),
        "routes": len(pages),
        "totals": totals,
        "strict": strict,
        "per_page": per_page,
    }


def _pct(value: int, total: int) -> str:
    return f"{value / total * 100:5.1f} %" if total else "    —  "


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 0
    for raw in argv[1:]:
        path = Path(raw)
        if not path.exists():
            print(f"{path}: not present — nothing to score yet")
            continue
        result = score(path)
        totals = result["totals"]
        strict = result["strict"]
        clicks = sum(totals.values())
        print(f"\n{path}")
        print(f"  routes {result['routes']} · clicks {clicks}")
        if not clicks:
            continue
        print("  whole-page rule (text, a row, a dialog, a canvas, or the control's own state):")
        for key in BUCKETS:
            print(f"    {key:<18} {totals[key]:>4}  ({_pct(totals[key], clicks)})")
        undeclared = totals["away_undeclared"]
        print(
            f"  F-35 — departures the control did not declare: {undeclared} of {clicks} ({_pct(undeclared, clicks).strip()})"
        )
        filtered = totals["filtered_in_place"]
        if filtered:
            print(
                f"  same page, query rewritten by the control: {filtered} (counted as in place when the page changed)"
            )
        print("  text-only rule (the audit's original reading, unchanged):")
        for key in ("in_place_answer", "dead"):
            print(f"    {key:<18} {strict[key]:>4}  ({_pct(strict[key], clicks)})")
        worst = sorted(result["per_page"], key=lambda item: -item[1]["away_undeclared"])[:5]
        if worst and worst[0][1]["away_undeclared"]:
            print("  pages with the most undeclared departures:")
            for route, counts in worst:
                if counts["away_undeclared"] == 0:
                    break
                print(
                    f"    {route:<24} undeclared {counts['away_undeclared']} · "
                    f"declared {counts['away_declared_class'] + counts['away_declared_name']} · "
                    f"in place {counts['in_place_answer']} · dead {counts['dead']}"
                )
        dead = sorted(result["per_page"], key=lambda item: -item[1]["dead"])[:5]
        if dead and dead[0][1]["dead"]:
            print("  pages with the most dead controls:")
            for route, counts in dead:
                if counts["dead"] == 0:
                    break
                print(f"    {route:<24} dead {counts['dead']} · in place {counts['in_place_answer']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
