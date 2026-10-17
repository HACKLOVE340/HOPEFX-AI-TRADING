# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What is left to fix, and what has not been audited — generated, not typed.

    python audit-2026-10/build_remaining.py            # write REMAINING.md
    python audit-2026-10/build_remaining.py --check    # exit 1 if the file drifted

## Why

The owner asks this question, twice so far, and each time the honest answer is a
list assembled by hand from four artifacts. A hand-assembled list has two failure
modes, both of which have already happened in this audit:

* a row that was fixed stays on the list (the register's Class column said
  `confirmed` for rows whose fixes landed three commits later), and
* a hole that was filled stays in "not audited" (the dark theme, once measured).

So the list is generated. Every number below is read from the artifact that
measures it, and every coverage gap is a *predicate over the repository* — the
row disappears on its own when the artifact lands. If a source cannot be read,
this script says so instead of printing a smaller list: an unread artifact is not
an empty one.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Final

REPO: Final = Path(__file__).resolve().parent.parent
AUDIT: Final = REPO / "audit-2026-10"
OUT: Final = AUDIT / "REMAINING.md"
REGISTER: Final = AUDIT / "FINDINGS.md"
BACKLOG: Final = AUDIT / "IMPLEMENTATION-BACKLOG.md"

STATUS_RE: Final = re.compile(
    r"\*\*(FIXED[^*]*|PART[ -]FIXED[^*]*|PARTLY FIXED[^*]*|MEASURED[^*]*|OPEN[^*]*|LANDED[^*]*|AWAITING[^*]*)\*\*"
)

#: The classifier the platform itself uses, imported rather than re-implemented.
#: Two rules for "is this row closed" is how a document ends up disagreeing with
#: the app that renders it — the first draft of this script counted 39 closed
#: where `/review/summary.json` counted 43, and both were "right" about different
#: questions. One implementation, or the number is not a number.
from core.review_surfaces import _findings_rows, _status_kind


class Unreadable(RuntimeError):
    """A source this document quotes could not be read."""


def read(path: Path) -> str:
    if not path.exists():
        shown = path.relative_to(REPO) if path.is_relative_to(REPO) else path
        raise Unreadable(f"{shown} is missing")
    return path.read_text(errors="ignore")


# ── the register ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Row:
    number: str
    ident: str
    title: str
    status: str

    @property
    def kind(self) -> str:
        return _status_kind(self.status)

    @property
    def partly(self) -> bool:
        # `PARTLY FIXED` contains `FIXED`, and the platform classifies a partial
        # fix as still open — so a partial fix is listed, not closed.
        return "PART" in self.status.upper()

    @property
    def closed(self) -> bool:
        # Exactly the platform's rule, so `REMAINING.md` and `/review/summary.json`
        # cannot print two different totals for the same register.
        return self.kind == "done"


def register_rows() -> list[Row]:
    # One parser, not just one status helper. The old generator deduplicated by
    # (rank, id), while the page did not. Distinct F-139/F-140 findings reuse those
    # identifiers; hiding the later subjects made the list two rows shorter and
    # its fixed count two smaller than the app. ID reconciliation is separate
    # work, never permission to discard a finding. Provenance comments are already
    # excluded by the shared parser.
    read(REGISTER)  # preserve this tool's explicit unreadable-source refusal
    parsed = _findings_rows(REGISTER.parent.parent)
    rows = [Row(r["rank"], r["id"], f"{r['id']} {r['title']}", r["status"]) for r in parsed]
    if not rows:
        raise Unreadable("no register rows parsed — the table shape changed")
    return rows


# ── the backlog ──────────────────────────────────────────────────────────────


def backlog_open() -> list[tuple[str, str]]:
    text = read(BACKLOG)
    open_rows: list[tuple[str, str]] = []
    for m in re.finditer(r"(?m)^### (.+)$", text):
        heading = m.group(1)
        if "FIXED" in heading.upper():
            continue
        open_rows.append((heading.split("—")[0].strip(), heading))
    return open_rows


# ── artefacts a coverage row depends on ──────────────────────────────────────


def json_pages(path: Path) -> int | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict) and isinstance(data.get("pages"), list):
        return len(data["pages"])
    return None


def json_live(path: Path) -> int | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return None
    pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(pages, list):
        return None
    return sum(int(p.get("below_live") or 0) for p in pages if isinstance(p, dict))


@dataclass(frozen=True)
class Gap:
    """One thing not audited, and the test that says so."""

    what: str
    evidence: str
    closed: Callable[[], bool]


def _dark_pass_artifact() -> Path | None:
    """The dark pass writing its result where the audit keeps measurements.

    The in-flight pass writes to /tmp first (a 20-minute run must not be lost to
    an edit), so either location counts, but the *committed* one is `colour/`."""
    for candidate in (AUDIT / "colour" / "contrast-rendered-dark.json", Path("/tmp/dark97b.json")):
        if candidate.exists():
            return candidate
    return None


def _colour_routes_measured() -> int | None:
    for candidate in (AUDIT / "colour" / "contrast-rendered.json", Path("/tmp/light97.json")):
        n = json_pages(candidate)
        if n:
            return n
    return None


def gaps() -> list[Gap]:
    def no_dark() -> bool:
        return _dark_pass_artifact() is not None

    def no_click_sweep() -> bool:
        n = json_pages(AUDIT / "drilldown" / "drilldown.json") or 0
        return n >= 97

    def no_pixel_pass_since_repair() -> bool:
        return (AUDIT / "colour" / "ground-sampling-2026-10-14.json").exists()

    def no_full_light_recensus() -> bool:
        n = _colour_routes_measured() or 0
        return n >= 97

    return [
        Gap(
            "**Dark theme across the platform.** A 6-route longitudinal probe is the only dark evidence "
            "in the repository; no dark census has ever been run.",
            "a full dark pass artifact (97 routes)",
            no_dark,
        ),
        Gap(
            "**Full light re-census on the current build.** The published full number predates roughly "
            "400 fixes; only the 12-route focus set was re-measured.",
            "a light pass covering every route",
            no_full_light_recensus,
        ),
        Gap(
            "**Operating-page click test.** Your own criterion — does a click produce its result *on this "
            "page* — is measured on a handful of routes out of 97.",
            "`drilldown/drilldown.json` covering every route",
            no_click_sweep,
        ),
        Gap(
            "**Pixel pass after the palette repairs.** The last screenshot sampling predates "
            "F-106…F-115, so the new palette is verified only in computed styles.",
            "a fresh `ground-sampling` artifact",
            no_pixel_pass_since_repair,
        ),
        Gap(
            "**Narrow viewports.** Every capture in this audit is 1200–1920 px wide; mobile components "
            "(`NuclearMobileView`, `MobilePage`) have never been measured at a phone width.",
            "a viewport pass at 390/768 px",
            lambda: False,
        ),
        Gap(
            "**Scrolled landing sections.** `/` and `/landing` carry the MC-11 caveat: `useInView` "
            "sections never fired, so their rows cannot be quoted.",
            "a scrolled re-test of the 9 wrappers",
            lambda: False,
        ),
        Gap(
            "**Behaviour audit of the unreferenced write routes.** They are counted; none has been "
            "exercised to see what it does when called.",
            "a per-route audit of the unreferenced set",
            lambda: False,
        ),
        Gap(
            "**Dynamic routes.** `/positions/:id`, `/journal/:id`, `/profile/:id` are measured with one "
            "id each; a second sample could land on different markup.",
            "multi-id sampling",
            lambda: False,
        ),
        Gap(
            "**AI Hub, device and geospatial surfaces** are reconciled in documents and covered by "
            "contract tests, but the geospatial provider contracts have no live implementation and "
            "every device reading is an emulated fixture.",
            "a live provider, or a labelled absence",
            lambda: False,
        ),
    ]


# ── measured counts ──────────────────────────────────────────────────────────


def ratchet() -> tuple[str, int | None, int | None]:
    """The banked literal counts, read from the baseline the ratchet writes."""
    path = REPO / "docs" / "FRONTEND_COLOUR_DEBT.json"
    if not path.exists():
        return "the ratchet baseline is missing", None, None
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        return "the ratchet baseline has an unexpected shape", None, None
    #: `{"files": {"<path>": <count>, ...}, "_total": <int>}` — the counts are the
    #: values, and `_total` must agree with their sum or the baseline is broken
    #: (a de-duplicated entry leaves a value behind, which is how a ratchet starts
    #: reporting a number nothing measured).
    files = data.get("files")
    total = data.get("_total")
    if isinstance(files, dict):
        values = [v for v in files.values() if isinstance(v, int)]
        literals = sum(values)
        agree = "" if total in (None, literals) else f" (baseline `_total` says {total} — disagreeing)"
        return f"{literals} literals in {len(files)} files{agree}", literals, len(files)
    if isinstance(total, int):
        return f"{total} literals", total, None
    return "the ratchet baseline has an unexpected shape", None, None


def injection_evidence() -> str:
    path = AUDIT / "design" / "colour-token-injected-defects.json"
    if not path.exists():
        return "**unreadable** — the injection evidence is missing"
    data = json.loads(path.read_text())
    # The artifact carries both: the harness's own accounting, and one verdict
    # row per injection. The accounting is what the page quotes, so it is what
    # this document quotes — read from the artifact rather than restated.
    have = [k for k in ("injected", "caught", "expected_green", "survived") if k in data]
    if have:
        return " · ".join(f"{k.replace('_', ' ')} {data[k]}" for k in have)
    rows = data.get("defects")
    if isinstance(rows, list) and rows:
        caught = sum(1 for r in rows if isinstance(r, dict) and str(r.get("result", "")).upper() == "CAUGHT")
        return f"{len(rows)} injected · {caught} caught"
    return "the injection evidence has an unexpected shape"


def review_counts() -> dict[str, int]:
    """What the running app itself reports, when it is running."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/review/summary.json", timeout=5) as resp:
            data = json.loads(resp.read())
        counts = data.get("counts")
        if isinstance(counts, dict):
            return {k: int(v) for k, v in counts.items() if isinstance(v, (int, float))}
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError) as exc:
        # Deliberate: the live counts are optional decoration on a document built from the
        # register. When the app is not running the document is still correct — but the reason
        # is printed rather than dropped, so "counts are absent" is never mistaken for "zero".
        print(
            f"build_remaining: live counts unavailable ({type(exc).__name__}); writing from the register",
            file=sys.stderr,
        )
    return {}


# ── the document ─────────────────────────────────────────────────────────────


def build() -> str:
    rows = register_rows()
    open_rows = [r for r in rows if not r.closed]
    partly = [r for r in open_rows if r.partly]
    unmarked = [r for r in open_rows if not r.status]
    status_counts: dict[str, int] = {}
    for r in rows:
        status_counts[r.kind] = status_counts.get(r.kind, 0) + 1

    backlog = backlog_open()
    ratchet_text, ratchet_entries, ratchet_files = ratchet()
    injection = injection_evidence()
    counts = review_counts()

    out: list[str] = []
    add = out.append
    add("# What remains — fixes, and what has not been audited")
    add("")
    add(
        "Generated by `audit-2026-10/build_remaining.py` from `FINDINGS.md`, "
        "`IMPLEMENTATION-BACKLOG.md`, the ratchet baseline, the injection evidence and the audit's "
        "own measurement files. **Do not edit by hand** — every figure is read from the artifact "
        "that measures it, and a coverage row disappears on its own when its artifact lands. "
        "`--check` fails when this file and its sources disagree; the commit is deliberately not "
        "quoted here, or the check would fail on every commit."
    )
    add("")
    add("## Fix-list — register rows that are not closed")
    add("")
    add(
        f"The register holds **{len(rows)} rows**; **{len(rows) - len(open_rows)}** are marked fixed — the "
        "same two numbers the running platform reports at `/review/summary.json`, because both read the "
        f"register with the same classifier. The **{len(open_rows)}** below are not closed."
    )
    add("")
    add("| row | id | finding | the register's Class cell |")
    add("|---|---|---|---|")
    for r in sorted(open_rows, key=lambda r: (not r.partly, r.number.zfill(3))):
        status = r.status or "_no status: the Class column still reads as pre-fix text_"
        add(f"| {r.number} | {r.ident} | {r.title[:104]} | **{r.kind}** · {status[:104]} |")
    add("")
    add(
        "*Statuses:* "
        + " · ".join(f"{k} {v}" for k, v in sorted(status_counts.items()))
        + f". *Partly fixed:* {len(partly)} · *no Class text at all:* {len(unmarked)} — a row with no "
        "class is not closed; it is un-reconciled."
    )
    add("")
    add("## Workstreams in the backlog with no FIXED marker")
    add("")
    add(
        f"**{len(backlog)}** sections. Each is either built-and-unverdicted, approved-and-unbuilt, or "
        "an owed reconciliation."
    )
    add("")
    for _ident, heading in backlog:
        add(f"- {heading}")
    add("")
    add("## Not yet audited")
    add("")
    live_gaps = [g for g in gaps() if not g.closed()]
    for g in live_gaps:
        add(f"- {g.what} *Closes when: {g.evidence}.*")
    if not live_gaps:
        add("- Nothing on this list is open.")
    add("")
    add("## Controls and debt, measured")
    add("")
    add("| measure | value | source |")
    add("|---|---|---|")
    add(f"| injected colour defects | {injection} | `audit-2026-10/design/colour-token-injected-defects.json` |")
    add(f"| hardcoded-colour ratchet | {ratchet_text} | `docs/FRONTEND_COLOUR_DEBT.json` |")
    if counts:
        add(
            f"| the running app's own counts | {counts.get('findings', '?')} findings · "
            f"{counts.get('done', '?')} done · {counts.get('confirmed', '?')} confirmed · "
            f"{counts.get('open', '?')} open · {counts.get('awaiting', '?')} awaiting | "
            "`/review/summary.json` |"
        )
    else:
        add(
            "| the running app's own counts | **not read** — the app is not answering on :8000 | `GET /review/summary.json` |"
        )
    add("")
    add("## Your decisions, not mine")
    add("")
    add(
        "- **Biometric authorization** — four scoping questions were asked and skipped; the design is "
        "committed and unbuilt until they are answered."
    )
    add(
        "- **F-150 residuals** — ruled 2026-10-15: staged yes — inventory the pre-existing branch CI "
        "failures and fix or quarantine them BEFORE widening `tests.yml` to `arena/**`. Still "
        "unanswered: whether hook installation should be enforced beyond bootstrap."
    )
    add(
        "- **DENSITY-CANNOT-REACH spacing** — ruled 2026-10-15: new ultra-exact role tokens (nothing "
        "moves at the default tier); the owner keeps a veto over individual tier values when the "
        "tokens are proposed."
    )
    add("- **origin/main's 2 newer commits** stay unreconciled with this branch until the owner decides.")
    add("")
    add("## Reproducing any figure above")
    add("")
    add("```bash")
    add("python audit-2026-10/build_remaining.py          # regenerate this file")
    add("python audit-2026-10/build_remaining.py --check  # exit 1 if it drifted")
    add("python scripts/frontend_colour_ratchet.py --check")
    add("python scripts/doc_metrics.py --check")
    add("```")
    add("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="exit 1 when REMAINING.md is stale")
    args = ap.parse_args()
    try:
        text = build()
    except Unreadable as exc:
        print(f"CANNOT GENERATE — {exc}")
        return 3
    if args.check:
        if not OUT.exists():
            print(f"{OUT.name} does not exist — run without --check to write it")
            return 1
        if OUT.read_text() != text:
            print(f"{OUT.name} is stale — regenerate it (a figure or a status moved)")
            return 1
        print(f"{OUT.name} matches its sources")
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(REPO)} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
