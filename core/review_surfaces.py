# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The audit's review surfaces, served by the application itself.

Why this exists. The work of this audit — eighteen review scenes for WP-07
step 3, the WP-10 saved-view surface, eight captured frames, a dozen
injected-defect evidence files, the findings register — all
lived in files under ``docs/audit/`` and ``audit-2026-10/``. Nothing in the
running platform linked to any of it, so the honest answer to "show me the
progress" was a filesystem path. A person who cannot see the work cannot judge
it, and a review surface nobody can reach is not a review surface.

What this mounts, and what it deliberately does not:

* ``GET /review/`` — the progress page: every finding with its status read from
  the register's own index table, every review surface with a link, every
  captured frame, and every deliberate-defect harness with its own numbers,
  parsed from the evidence files. **Derived from the artifacts, never retyped**:
  if the register says a finding is fixed and the evidence JSON disagrees, the
  page shows both, because both are what the files say.
* ``GET /review/surface/{path}`` — one prototype document from
  ``docs/audit/prototypes/``.
* ``GET /review/evidence/{name}`` — one evidence file from
  ``audit-2026-10/design/`` (JSON is pretty-printed; PNGs are served as images so
  a captured frame can be looked at rather than described).
* ``GET /review/doc/{name}`` — the register and the backlog, rendered as text.

Access: **no authentication, and that is a deliberate decision to state rather
than leave implied.** These documents contain no account data, no credentials and
no live figures — the prototype fixtures are synthetic and the evidence files
hold test counts. Requiring a superadmin session to read the audit's own progress
page would put the work behind the thing being audited. Everything served is
allowlisted by extension, matched against an explicit pattern, confined to its
directory after resolution, and returned with a `default-src 'none'` policy that
permits inline script and style only (the prototype documents are self-contained
single files) and permits no network access at all.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response

from infrastructure.logging import get_logger

logger = get_logger(__name__)

#: Where the review material lives, relative to the repository root.
PROTOTYPES_DIR = Path("docs") / "audit" / "prototypes"
EVIDENCE_DIR = Path("audit-2026-10") / "design"
REGISTER_FILE = Path("audit-2026-10") / "FINDINGS.md"
BACKLOG_FILE = Path("audit-2026-10") / "IMPLEMENTATION-BACKLOG.md"

#: Documents the page will render as text, by name. A closed set: an arbitrary
#: path is never rendered from the repository.
DOCS: dict[str, Path] = {
    "findings": REGISTER_FILE,
    "backlog": BACKLOG_FILE,
}

#: Extensions the surfaces may be served with, and the media type each gets.
SURFACE_TYPES = {".html": "text/html; charset=utf-8", ".md": "text/markdown; charset=utf-8"}
EVIDENCE_TYPES = {
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".md": "text/markdown; charset=utf-8",
}

#: The policy the review documents are served under. `default-src 'none'` means
#: the document cannot fetch, frame, or connect to anything; inline script and
#: style are what a self-contained review document needs. Nothing here weakens
#: the application's own CSP — this applies to `/review/` paths only, which the
#: security-headers middleware leaves to this handler (see `core/middleware.py`).
REVIEW_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'none'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)

#: A path segment that cannot be a traversal: it must start alphanumeric.
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")

router = APIRouter(tags=["review"])


# ── Reading the artifacts ────────────────────────────────────────────────────


def _findings_rows(root: Path) -> list[dict[str, str]]:
    """The register's own index table, read as data.

    The table is the document's summary of itself: `| # | **F-xx** title | status
    | why it ranks here |`. Parsing it means the progress page cannot disagree
    with the register — the page has no independent opinion to disagree with.
    """
    register = root / REGISTER_FILE
    if not register.exists():
        return []
    rows: list[dict[str, str]] = []
    for line in register.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("| ") or line.startswith("| # ") or set(line.strip()) <= set("|- "):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not cells[0].isdigit():
            continue
        finding, klass, why = cells[1], cells[2], " | ".join(cells[3:])
        identifier = finding.split()[0].strip("*")
        rows.append(
            {
                "rank": cells[0],
                "id": identifier,
                "title": finding.replace("**", "").replace(identifier, "", 1).strip(" —-"),
                "status": klass,
                "summary": why,
            }
        )
    return rows


_INLINE_CODE = re.compile(r"`([^`]+)`")
_INLINE_BOLD = re.compile(r"\*\*([^*]+)\*\*")


def _excerpt(text: str, limit: int) -> str:
    """A truncated excerpt that does not leave a stray markdown marker behind.

    Three of the register's summaries are longer than the column, and cutting one
    mid-``**bold**`` printed a literal marker on the page.
    """
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if cut.count("**") % 2:
        cut = cut[: cut.rfind("**")]
    if cut.count("`") % 2:
        cut = cut[: cut.rfind("`")]
    return cut.rstrip() + " …"


def _inline_md(text: Any) -> str:
    """A tiny, safe subset of inline markdown for the artifacts' own prose.

    The register and the evidence files are markdown, so their text arrives with
    ``**FIXED 2026-10-13**`` in it; printed raw on a page, that reads as a typo
    rather than as emphasis. Bold and code are converted **after** escaping, so
    the result cannot introduce markup the documents did not contain. Underscores
    are deliberately left alone: half the identifiers in these documents are full
    of them, and ``_apply_risk_checks()`` must not become italics.
    """
    safe = html.escape(str(text), quote=False)
    safe = _INLINE_CODE.sub(lambda m: f"<code>{m.group(1)}</code>", safe)
    return _INLINE_BOLD.sub(lambda m: f"<strong>{m.group(1)}</strong>", safe)


def _status_kind(status_text: str) -> str:
    """Which bucket a row's class belongs to, read from the register's own words.

    The register's third column is its **Class** — "confirmed defect / suspected /
    design decision / suggestion" — an audit classification, not a fix state. Rows
    it has since closed replace that word with the closure. This function maps the
    two without inventing a third meaning: a row that still reads `confirmed` is a
    confirmed defect the register has not marked fixed, which is the register's
    word and not a claim about the current code.

    Order matters. F-79's class reads "MEASURED 2026-10-13 · workstream open" —
    the measurement landed and the workstream did not — so "open" is tested before
    any closure word, and the pill shows the whole sentence either way.
    """
    text = status_text.lower()
    if "await" in text or "verdict" in text:
        return "awaiting"
    if "open" in text or "blocked" in text:
        return "open"
    if "fixed" in text or "landed" in text or "measured" in text:
        return "done"
    if "confirmed" in text or "suspected" in text:
        return "confirmed"
    return "other"


def _surfaces(root: Path) -> list[dict[str, Any]]:
    """Every prototype document, with the brief beside it when there is one."""
    directory = root / PROTOTYPES_DIR
    if not directory.exists():
        return []
    found: list[dict[str, Any]] = []
    for path in sorted(directory.rglob("*.html")):
        brief = path.parent / "README.md"
        summary = ""
        if brief.exists():
            for paragraph in brief.read_text(encoding="utf-8", errors="replace").split("\n\n"):
                text = " ".join(paragraph.split())
                if text and not text.startswith("#"):
                    summary = text[:400]
                    break
        found.append(
            {
                "name": path.name,
                "group": path.parent.name,
                "summary": summary,
                "href": f"/review/surface/{path.relative_to(directory).as_posix()}",
            }
        )
    return found


def _verdict_text(value: Any) -> str:
    """Whatever an artifact states as its verdict, as one short readable line.

    The artifacts are not uniform: most state ``verdict: "PASS"``, and the F-33
    live check states ``verdict: {"url_live": {...}, "url_dead": {...}}`` — a
    mapping of per-instance checks. Reading that shape as if it were a string
    put a Python dict where the page expects text, and it reached a reader twice:
    the server-rendered table printed it as one 2 216 px unbroken word (sideways
    scroll at 1440), and the React page crashed the whole route (`Minified React
    error #31 … object with keys {url_live, url_dead}`) — the page's own error
    boundary replaced the register with an error card, which is precisely the
    "it doesn't show anything" complaint this surface exists to answer.

    So the normalisation happens here, once, where every reader gets the same
    string, and it is *derived from what the file says* rather than re-judged:
    nested mappings are summarised by counting the checks each one states.
    """
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "PASS" if value else "FAIL"
    if isinstance(value, dict):
        parts: list[str] = []
        for key, sub in value.items():
            if isinstance(sub, dict):
                leaves = [v for v in sub.values() if isinstance(v, bool)]
                parts.append(
                    f"{key}: {sum(leaves)}/{len(leaves)} stated checks true"
                    if leaves
                    else f"{key}: no boolean check stated"
                )
            elif isinstance(sub, bool):
                parts.append(f"{key}: {'true' if sub else 'false'}")
            elif sub is None:
                parts.append(f"{key}: not stated")
            else:
                parts.append(f"{key}: {sub}")
        return " · ".join(parts) if parts else "an empty mapping"
    if isinstance(value, (list, tuple)):
        return " · ".join(_verdict_text(item) for item in value) if value else "an empty list"
    return str(value)


def _verdict_state(value: Any) -> str:
    """Which pill the verdict earns: pass / fail / mixed / unstated.

    Separate from the text because the text is the file's own wording and must
    stay that way, while the pill is the page's summary of it. A mapping of
    checks counts as a pass only when every boolean it states is true; a mapping
    that states none is *unstated*, never a pass — an unmeasured value is absent.
    """
    if value is None or value == "":
        return "unstated"
    if isinstance(value, bool):
        return "pass" if value else "fail"
    if isinstance(value, str):
        upper = value.strip().upper()
        if upper == "PASS":
            return "pass"
        if upper == "FAIL":
            return "fail"
        return "unstated"
    leaves = _boolean_leaves(value)
    if not leaves:
        return "unstated"
    if all(leaves):
        return "pass"
    return "fail" if not any(leaves) else "mixed"


def _boolean_leaves(value: Any) -> list[bool]:
    """Every boolean stated anywhere in a nested structure, in order."""
    if isinstance(value, bool):
        return [value]
    if isinstance(value, dict):
        return [leaf for sub in value.values() for leaf in _boolean_leaves(sub)]
    if isinstance(value, (list, tuple)):
        return [leaf for sub in value for leaf in _boolean_leaves(sub)]
    return []


def _harnesses(root: Path) -> list[dict[str, Any]]:
    """Every deliberate-defect harness, with the numbers its own evidence states."""
    directory = root / EVIDENCE_DIR
    if not directory.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*-injected-defects.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows.append({"name": path.name, "error": "unreadable", "href": f"/review/evidence/{path.name}"})
            continue
        suite = payload.get("suite", path.name)
        if isinstance(suite, (list, tuple)):
            # A round may run more than one file, and the control that does says so
            # with a list. Rendered raw it reached the page as a Python repr
            # ("['src/test/a.tsx', 'src/test/b.tsx']"), which is a shape leaking into
            # a surface rather than a name.
            suite = ", ".join(str(item) for item in suite)
        elif not isinstance(suite, str):
            suite = path.name
        rows.append(
            {
                "name": suite,
                "harness": payload.get("harness", ""),
                "injected": payload.get("injected"),
                "survived": len(payload.get("survived") or []),
                "bad": payload.get("bad"),
                "verdict": _verdict_text(payload.get("verdict")),
                "verdict_state": _verdict_state(payload.get("verdict")),
                "at": payload.get("at", ""),
                "href": f"/review/evidence/{path.name}",
            }
        )
    return rows


def _runs(root: Path) -> list[dict[str, Any]]:
    """The runs that measured the review surfaces, read from their own artifacts.

    Two shapes live in `design/`: the injected-defect rounds (`verdict`,
    `injected`, `survived`) and the browser traversals (`scenes`,
    `console_errors`, `page_errors`, `off_file_requests`, `loaded`). Rather than
    invent a verdict, this reports the fields the file itself states and, where a
    file states none, shows the raw measurement instead — a page that decides a
    browser run was clean has decided something the run did not say.
    """
    directory = root / EVIDENCE_DIR
    if not directory.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        if path.name.endswith("-injected-defects.json"):
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        subject = str(payload.get("prototype") or payload.get("harness") or path.stem)
        row: dict[str, Any] = {
            "name": path.name,
            "subject": Path(subject).name,
            "at": payload.get("at", ""),
            "href": f"/review/evidence/{path.name}",
            "verdict": _verdict_text(payload.get("verdict")),
            "verdict_state": _verdict_state(payload.get("verdict")),
            "injected": payload.get("injected"),
        }
        scenes = payload.get("scenes")
        if isinstance(scenes, list):
            row["kind"] = "browser traversal"
            row["scenes"] = len(scenes)
            row["loaded"] = payload.get("loaded")
            for field in ("console_errors", "page_errors", "off_file_requests"):
                value = payload.get(field)
                row[field] = len(value) if isinstance(value, list) else None
        elif payload.get("passed") is not None or payload.get("failed") is not None:
            row["kind"] = "browser checks"
            row["passed"] = payload.get("passed")
            row["failed"] = payload.get("failed")
        else:
            row["kind"] = "record"

        if is_injected_control(payload):
            # A run that states what it injected and what survived is a *control*:
            # its verdict is about the instrument, not about the platform. WP-12's
            # round used to record only the defective copy's own FAIL, which the
            # page then showed as a failing run — a control reading as an outage,
            # the same class of error as an outage reading as a control.
            row["kind"] = "injected control"
            row["caught"] = int(payload["injected"]) - len(payload["survived"])
            row["survived"] = list(payload["survived"])
            row["verdict_state"] = "pass" if not payload["survived"] else "fail"
        elif row.get("kind") == "browser traversal" and "injected" in Path(str(subject)).name.lower():
            # A traversal of a defective copy that does *not* state its accounting.
            # The name is all we have, and a name is not evidence: this is recorded
            # as what it is — a run whose verdict we cannot read as news about the
            # platform either way — rather than softened into a pass or reported as
            # an outage. Every round in the tree states its accounting, so this
            # branch is the honest fallback and never the path the surfaces take.
            row["kind"] = "browser traversal (defective copy, accounting unstated)"
            row["verdict_state"] = "unstated"

        row["measurement"] = _measurement(row)
        rows.append(row)
    return rows


def is_injected_control(payload: dict[str, Any]) -> bool:
    """Does this artifact state its own injected-defect accounting?

    The two fields are what make a round a control: how many defects were
    deliberately introduced, and which of them the checks failed to notice. A run
    reporting only the *page's* verdict cannot say that, so it is not news about
    the instrument and must not be read as a control's pass.
    """
    injected = payload.get("injected")
    survived = payload.get("survived")
    return isinstance(injected, int) and injected > 0 and isinstance(survived, list)


def _measurement(row: dict[str, Any]) -> str:
    """One honest line for a run, built from the fields the file actually has."""
    kind = row.get("kind")
    if kind == "browser traversal":
        parts = [f"{row.get('scenes', 0)} scenes"]
        if row.get("loaded") is False:
            parts.append("the document did not load")
        for field, label in (
            ("console_errors", "console errors"),
            ("page_errors", "page errors"),
            ("off_file_requests", "off-file requests"),
        ):
            value = row.get(field)
            parts.append(f"{value} {label}" if value is not None else f"{label} not reported")
        return " · ".join(parts)
    if kind == "browser checks":
        return f"{row.get('passed')} passed · {row.get('failed')} failed"
    if kind == "injected control":
        injected, survived = row.get("injected") or 0, row.get("survived") or []
        caught = int(injected) - len(survived)
        if survived:
            return f"{injected} injected · {caught} caught · {len(survived)} SURVIVED: {', '.join(map(str, survived))}"
        return f"{injected} injected · {caught} caught — every injected defect was detected"
    if kind == "browser traversal (defective copy, accounting unstated)":
        return (
            f"{row.get('scenes', 0)} scenes · {len(row.get('failures') or [])} failures, "
            "on a copy the artifact does not identify as a control"
        )
    if row.get("injected") is not None:
        return f"{row['injected']} injected"
    return "no measurement fields in the file"


def _frames(root: Path) -> list[dict[str, str]]:
    directory = root / EVIDENCE_DIR
    if not directory.exists():
        return []
    return [
        {
            "name": path.name,
            "href": f"/review/evidence/{path.name}",
            "group": "frames" if "frame" in path.name else "evidence",
        }
        for path in sorted(directory.glob("*.png"))
    ]


def _evidence_files(root: Path) -> list[dict[str, str]]:
    directory = root / EVIDENCE_DIR
    if not directory.exists():
        return []
    return [
        {"name": path.name, "href": f"/review/evidence/{path.name}"}
        for path in sorted(directory.iterdir())
        if path.is_file() and path.suffix in EVIDENCE_TYPES and path.suffix != ".png"
    ]


# ── Serving a file, safely ───────────────────────────────────────────────────


def _confine(root: Path, directory: Path, relative: str) -> Path:
    """Resolve one relative path inside one directory, or refuse.

    Same two guards the SPA asset server uses: every segment must begin with an
    alphanumeric (so `.` and `..` cannot *be* a segment), and the resolved file
    must still be inside the directory afterwards. A refusal is a 404 — the
    response does not distinguish "escaped" from "absent".
    """
    segments = [segment for segment in relative.split("/") if segment]
    if not segments or len(segments) > 6 or not all(_SEGMENT_RE.fullmatch(seg) for seg in segments):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such review file")
    base = (root / directory).resolve()
    candidate = base.joinpath(*segments).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such review file") from exc
    if not candidate.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such review file")
    return candidate


def _review_headers(media_type: str) -> dict[str, str]:
    return {
        "Content-Security-Policy": REVIEW_CSP,
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, nofollow",
        "Content-Type": media_type,
    }


# ── The progress page ────────────────────────────────────────────────────────


def _summary(root: Path) -> dict[str, Any]:
    """The progress page's data, as data.

    The same readers back both this and the HTML page, so the React page and the
    no-JavaScript page cannot drift apart — and neither can invent a number.
    """
    findings = _findings_rows(root)
    surfaces = _surfaces(root)
    harnesses = _harnesses(root)
    frames = _frames(root)
    runs = _runs(root)
    evidence = _evidence_files(root)
    counts = {"done": 0, "awaiting": 0, "open": 0, "confirmed": 0, "other": 0}
    for row in findings:
        counts[_status_kind(row["status"])] += 1
    return {
        "counts": {
            "findings": len(findings),
            **counts,
            "surfaces": len(surfaces),
            "harnesses": len(harnesses),
            "harnesses_passing": sum(1 for row in harnesses if row.get("verdict") == "PASS"),
            "runs": len(runs),
            "injected": sum(int(row.get("injected") or 0) for row in harnesses),
            "frames": len(frames),
        },
        "findings": [{**row, "kind": _status_kind(row["status"])} for row in findings],
        "awaiting": [row for row in findings if _status_kind(row["status"]) == "awaiting"],
        "surfaces": surfaces,
        "harnesses": harnesses,
        "runs": runs,
        "frames": frames,
        "evidence": evidence,
        "documents": [
            {"name": "findings", "title": "FINDINGS.md — the register, every finding in full", "href": "/review/doc/findings"},
            {"name": "backlog", "title": "IMPLEMENTATION-BACKLOG.md — the backlog with its evidence rows", "href": "/review/doc/backlog"},
        ],
    }


def _render_index(root: Path) -> str:
    findings = _findings_rows(root)
    surfaces = _surfaces(root)
    harnesses = _harnesses(root)
    frames = _frames(root)
    runs = _runs(root)
    evidence = _evidence_files(root)

    counts = {"done": 0, "awaiting": 0, "open": 0, "confirmed": 0, "other": 0}
    for row in findings:
        counts[_status_kind(row["status"])] += 1
    proven = sum(1 for row in harnesses if row.get("verdict") == "PASS")
    injected = sum(int(row.get("injected") or 0) for row in harnesses)

    def esc(value: Any) -> str:
        return html.escape(str(value), quote=True)

    parts: list[str] = []
    add = parts.append
    add("<!doctype html><html lang='en'><head><meta charset='utf-8'>")
    add("<meta name='viewport' content='width=device-width, initial-scale=1'>")
    add("<title>Audit review surfaces — HOPEFX</title><style>")
    add(
        """
:root{--ink:#12161c;--muted:#5b6672;--line:#e3e7ec;--bg:#f7f8fa;--card:#fff;
--done:#0b7a45;--done-bg:#e8f6ee;--await:#8a5a00;--await-bg:#fdf3e0;--open:#a32626;--open-bg:#fdecec;--conf:#3d4a5a;--conf-bg:#eef1f5;
--accent:#1f4fd8;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif}
header{position:sticky;top:0;z-index:5;background:rgba(255,255,255,.92);backdrop-filter:blur(8px);
border-bottom:1px solid var(--line);padding:18px 28px}
h1{margin:0 0 4px;font-size:20px;letter-spacing:-.01em}
.sub{color:var(--muted);font-size:13px}
.wrap{max-width:1180px;margin:0 auto;padding:26px 28px 80px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px;margin:6px 0 26px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile .n{font-size:26px;font-weight:650;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.tile .k{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.06em}
section{margin:0 0 34px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin:0 0 12px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);
border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top;
overflow-wrap:anywhere}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);background:#fbfcfd}
tr:last-child td{border-bottom:none}
td.id{font-family:var(--mono);font-size:12px;white-space:nowrap;color:var(--muted)}
td.title{font-weight:560}
td.why{color:var(--muted);font-size:13px;width:44ch;max-width:44ch}
.pill{display:inline-block;font-size:11px;padding:3px 9px;border-radius:999px;white-space:nowrap;
border:1px solid transparent;font-weight:600}
.pill.done{color:var(--done);background:var(--done-bg);border-color:#bfe6cf}
.pill.awaiting{color:var(--await);background:var(--await-bg);border-color:#f0dcae}
.pill.open{color:var(--open);background:var(--open-bg);border-color:#f3c9c9}
.pill.other{color:var(--muted);background:#f1f3f6;border-color:var(--line)}
.pill.confirmed{color:var(--conf);background:var(--conf-bg);border-color:#dde3ea}
.pill.control{color:#3b4a63;background:#eef2f8;border-color:#d5dfec}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.card h3{margin:0 0 6px;font-size:15px}
.card p{margin:0 0 12px;color:var(--muted);font-size:13px}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.btn{display:inline-block;border:1px solid var(--line);border-radius:8px;padding:7px 12px;font-size:13px;
background:#fbfcfd}
.frames{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}
figure{margin:0;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
figure img{display:block;width:100%;height:auto;background:#0e1116}
figcaption{padding:9px 12px;font-family:var(--mono);font-size:11px;color:var(--muted)}
ul.plain{list-style:none;margin:0;padding:0}
ul.plain li{padding:7px 0;border-bottom:1px solid var(--line);font-size:13px}
ul.plain li:last-child{border-bottom:none}
code{font-family:var(--mono);font-size:12px;background:#f1f3f6;padding:1px 5px;border-radius:4px}
.note{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);
border-radius:8px;padding:12px 14px;color:var(--muted);font-size:13px}
footer{color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:14px}
"""
    )
    add("</style></head><body>")
    add("<header><h1>Audit review surfaces</h1>")
    add(
        "<div class='sub'>Everything this audit has built, served by the application itself. "
        "Counts are parsed from the register and the evidence files — this page has no independent "
        "opinion to disagree with them.</div></header>"
    )
    add("<div class='wrap'>")

    add("<div class='tiles'>")
    for number, label in (
        (len(findings), "findings in the register"),
        (counts["done"], "rows the register marks closed"),
        (counts["awaiting"], "awaiting your verdict"),
        (counts["open"], "rows naming open work"),
        (counts["confirmed"], "rows still classed confirmed"),
        (len(surfaces), "review surfaces"),
        (len(runs), "measured runs"),
        (f"{injected}", "deliberate defects injected"),
        (f"{proven}/{len(harnesses)}", "harnesses proven able to fail"),
    ):
        add(f"<div class='tile'><div class='n'>{esc(number)}</div><div class='k'>{esc(label)}</div></div>")
    add("</div>")

    if counts["awaiting"]:
        pending = [row for row in findings if _status_kind(row["status"]) == "awaiting"]
        add("<section><h2>Waiting on you</h2><div class='cards'>")
        for row in pending:
            add(
                "<div class='card'><h3>"
                + _inline_md(row["id"] + " — " + row["title"])
                + "</h3><p>"
                + _inline_md(row["status"])
                + "</p><p>"
                + _inline_md(_excerpt(row["summary"], 260))
                + "</p>"
                + "<span class='btn'>tell your agent the verdict — it is recorded in the register</span>"
                + "</div>"
            )
        add("</div></section>")

    add("<section><h2>Review surfaces</h2><div class='cards'>")
    for surface in surfaces:
        add(
            "<div class='card'><h3>"
            + esc(surface["group"])
            + "</h3><p>"
            + esc(surface["summary"] or "A self-contained review document.")
            + "</p><a class='btn' href='"
            + esc(surface["href"])
            + "'>open the surface</a></div>"
        )
    add("</div></section>")

    add("<section><h2>Captured frames</h2><div class='frames'>")
    for frame in frames:
        add(
            "<figure><a href='"
            + esc(frame["href"])
            + "'><img loading='lazy' src='"
            + esc(frame["href"])
            + "' alt='"
            + esc(frame["name"])
            + "'></a><figcaption>"
            + esc(frame["name"])
            + "</figcaption></figure>"
        )
    add("</div></section>")

    add("<section><h2>Controls, and the defects that prove they work</h2><table>")
    add(
        "<tr><th>suite</th><th>harness</th><th>injected</th><th>survived</th><th>verdict</th><th>evidence</th></tr>"
    )
    for row in harnesses:
        verdict = row.get("verdict", "")
        pill = {"pass": "done", "fail": "open", "mixed": "open", "unstated": "other", "control": "control"}[
            row.get("verdict_state") or "unstated"
        ]
        add(
            "<tr><td class='title'>"
            + esc(row.get("name", ""))
            + "</td><td class='id'>"
            + esc(Path(str(row.get("harness", ""))).name)
            + "</td><td>"
            + esc(row.get("injected", ""))
            + "</td><td>"
            + esc(row.get("survived", ""))
            + "</td><td><span class='pill "
            + pill
            + "'>"
            + esc(verdict or "unknown")
            + "</span></td><td><a href='"
            + esc(row.get("href", "#"))
            + "'>raw</a></td></tr>"
        )
    add("</table></section>")

    add("<section><h2>Runs that measured the surfaces</h2><table>")
    add("<tr><th>run</th><th>subject</th><th>kind</th><th>what the file states</th><th>verdict</th><th>raw</th></tr>")
    for row in runs:
        verdict = row.get("verdict") or "—"
        pill = {"pass": "done", "fail": "open", "mixed": "open", "unstated": "other", "control": "control"}[
            row.get("verdict_state") or "unstated"
        ]
        add(
            "<tr><td class='id'>"
            + _inline_md(row["name"])
            + "</td><td class='title'>"
            + esc(row["subject"])
            + "</td><td class='id'>"
            + esc(row.get("kind", ""))
            + "</td><td class='why'>"
            + _inline_md(row["measurement"])
            + "</td><td><span class='pill "
            + pill
            + "'>"
            + esc(verdict)
            + "</span></td><td><a href='"
            + esc(row["href"])
            + "'>raw</a></td></tr>"
        )
    add("</table><p class='sub'>A verdict is shown only where the file states one; where it states none, "
        "the measurement is shown rather than a judgement this page invented.</p></section>")

    add("<section><h2>Findings</h2><table>")
    add(
        "<tr><th>#</th><th>id</th><th>finding</th><th>the register's class</th>"
        "<th>why it ranks here</th></tr>"
    )
    for row in findings:
        kind = _status_kind(row["status"])
        add(
            "<tr><td class='id'>"
            + esc(row["rank"])
            + "</td><td class='id'>"
            + esc(row["id"])
            + "</td><td class='title'>"
            + _inline_md(row["title"])
            + "</td><td><span class='pill "
            + kind
            + "'>"
            + _inline_md(row["status"])
            + "</span></td><td class='why'>"
            + _inline_md(_excerpt(row["summary"], 300))
            + "</td></tr>"
        )
    add(
        "</table><p class='sub'>The class is the register's word, shown verbatim. A row that still "
        "reads <em>confirmed</em> is a confirmed defect the register has not marked closed — not a "
        "claim that the code is still wrong, and not a claim that it was fixed.</p></section>"
    )

    add("<section><h2>Documents and evidence files</h2>")
    add(
        "<ul class='plain'><li><a href='/review/doc/findings'>FINDINGS.md</a> — the register, every "
        "finding in full</li><li><a href='/review/doc/backlog'>IMPLEMENTATION-BACKLOG.md</a> — the "
        "backlog, with the evidence row for each item</li>"
    )
    for item in evidence:
        add("<li><a href='" + esc(item["href"]) + "'>" + esc(item["name"]) + "</a></li>")
    add("</ul></section>")

    add(
        "<div class='note'>These documents contain no account data and no live figures: the prototype "
        "fixtures are synthetic and the evidence files hold test counts. That is why this page needs no "
        "session — the audit's own progress should not be behind the thing being audited.</div>"
    )
    add("<footer>Served by <code>core/review_surfaces.py</code> from the repository's own artifacts.</footer>")
    add("</div></body></html>")
    return "".join(parts)


# ── Routes ───────────────────────────────────────────────────────────────────


def mount(app: Any, root: Path) -> None:
    """Register the review routes on the application, before any catch-all."""
    root = Path(root).resolve()

    @router.get("/review/", response_class=HTMLResponse, include_in_schema=False)
    async def review_index() -> HTMLResponse:
        page = _render_index(root)
        return HTMLResponse(page, headers=_review_headers("text/html; charset=utf-8"))

    @router.get("/review/surface/{path:path}", include_in_schema=False)
    async def review_surface(path: str) -> Response:
        file = _confine(root, PROTOTYPES_DIR, path)
        media_type = SURFACE_TYPES.get(file.suffix.lower())
        if media_type is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such review file")
        return FileResponse(str(file), media_type=media_type, headers=_review_headers(media_type))

    @router.get("/review/summary.json", include_in_schema=False)
    async def review_summary() -> Response:
        """The progress page's numbers, for the React page to render in-app."""
        payload = json.dumps(_summary(root))
        return PlainTextResponse(payload, headers=_review_headers("application/json; charset=utf-8"))

    @router.get("/review/evidence/{name}", include_in_schema=False)
    async def review_evidence(name: str) -> Response:
        file = _confine(root, EVIDENCE_DIR, name)
        media_type = EVIDENCE_TYPES.get(file.suffix.lower())
        if media_type is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such review file")
        if file.suffix.lower() == ".json":
            try:
                pretty = json.dumps(json.loads(file.read_text(encoding="utf-8")), indent=2)
            except (OSError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"the evidence file could not be parsed as JSON ({type(exc).__name__})",
                ) from exc
            return PlainTextResponse(pretty, headers=_review_headers("application/json; charset=utf-8"))
        return FileResponse(str(file), media_type=media_type, headers=_review_headers(media_type))

    @router.get("/review/doc/{name}", include_in_schema=False)
    async def review_doc(name: str) -> Response:
        target = DOCS.get(name)
        if target is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such review document")
        file = (root / target).resolve()
        if not file.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="the document is not in this checkout")
        return FileResponse(str(file), media_type="text/plain; charset=utf-8", headers=_review_headers("text/plain; charset=utf-8"))

    app.include_router(router)
    logger.info("Audit review surfaces mounted at /review/ (progress page, prototypes, evidence)")
