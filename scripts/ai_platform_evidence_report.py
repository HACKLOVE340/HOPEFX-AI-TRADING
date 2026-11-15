#!/usr/bin/env python3
"""Generate an evidence-only matrix for the HOPEFX AI reference catalogue.

This tool never calls providers, installs dependencies, places trades, or upgrades
an implementation claim. It reports what is present in the checkout and what has
not yet been audited.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_STATUS = {
    "implemented",
    "partial",
    "reference-only",
    "static-only",
    "roadmap",
    "blocked",
    "not-applicable",
}
ALLOWED_VERIFICATION = {"static", "unit", "component", "integration", "live-canary", "unverified"}


def parse_catalogue(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    line_pattern = re.compile(r"^R-(\d+)\s+—\s+(.+?)\s*$")
    for line in text.splitlines():
        match = line_pattern.match(line)
        if not match:
            continue
        ident = f"R-{int(match.group(1)):02d}"
        if ident not in seen:
            rows.append({"id": ident, "title": match.group(2)})
            seen.add(ident)

    # The original uploaded catalogue may not be present in a clean checkout.
    # The tracked measured register is a sufficient local title index, but only
    # its primary Register table is authoritative here; later rights tables
    # repeat some IDs and must not duplicate matrix rows.
    if not rows and "## Register" in text:
        section = text.split("## Register", 1)[1].split("## Licence reading", 1)[0]
        table_pattern = re.compile(r"^\|\s*R-(\d+)\s*\|\s*([^|]+?)\s*\|")
        for line in section.splitlines():
            match = table_pattern.match(line)
            if not match:
                continue
            ident = f"R-{int(match.group(1)):02d}"
            if ident not in seen:
                rows.append({"id": ident, "title": match.group(2).strip()})
                seen.add(ident)

    if not rows:
        raise ValueError(f"No R-NN catalogue rows found in {path}")
    return rows


def resolve_catalogue(
    repo: Path,
    requested: Path | None = None,
    uploaded: Path = Path("/home/ubuntu/upload/Pasted_content_07.txt"),
) -> Path:
    if requested is not None:
        return requested.resolve()
    if uploaded.is_file():
        return uploaded.resolve()
    tracked_register = repo / "docs" / "ai" / "research" / "REFERENCE_REGISTER_91.md"
    if tracked_register.is_file():
        return tracked_register.resolve()
    raise FileNotFoundError(
        "No catalogue supplied and neither the uploaded catalogue nor "
        f"{tracked_register} is present. Pass --catalogue explicitly."
    )


def first_match(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            return match.group(1).strip(" `*_|").lower()
    return None


def extract_report_fields(report: Path) -> dict[str, object]:
    text = report.read_text(encoding="utf-8", errors="replace")
    status = first_match(
        text,
        [
            r"\*\*status\*\*\s*[:|]\s*`?([a-z-]+)",
            r"\|\s*`?status`?\s*\|\s*`?([a-z-]+)",
            r"\*\*disposition\*\*\s*[:|]\s*`?([a-z-]+)",
            r"\*\*classification\*\*\s*[:|]\s*`?([a-z-]+)",
        ],
    )
    verification = first_match(
        text,
        [
            r"\*\*verification level\*\*\s*[:|]\s*`?([a-z-]+)",
            r"\|\s*`?verification_level`?\s*\|\s*`?([a-z-]+)",
            r"\|\s*verification level\s*\|\s*`?([a-z-]+)",
        ],
    )
    if status not in ALLOWED_STATUS:
        status = None
    if verification not in ALLOWED_VERIFICATION:
        verification = None
    local_records = sorted(set(re.findall(r"docs/ai/research/2026-10-17/[A-Za-z0-9_./-]+\.md", text)))
    blockers: list[str] = []
    for line in text.splitlines():
        if re.search(r"blocker|missing work|missing evidence|not found|does not exist|absent", line, re.I):
            clean = re.sub(r"^\s*[-*#|:` ]+", "", line).strip()
            clean = clean.strip("|").strip()
            if clean and clean not in blockers:
                blockers.append(clean[:300])
        if len(blockers) >= 8:
            break
    return {
        "report": str(report),
        "status": status,
        "verification_level": verification,
        "local_records_mentioned": local_records,
        "blocker_evidence": blockers,
        "report_bytes": report.stat().st_size,
    }


def build_rows(repo: Path, catalogue: Path, reports_dir: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in parse_catalogue(catalogue):
        number = int(item["id"].split("-")[1])
        report = reports_dir / f"reference-{number:02d}.md"
        if report.exists():
            fields = extract_report_fields(report)
            # A generated static-only report is evidence inventory, not a
            # substantive reference audit. Keep it visible without inflating
            # the audited count or implying runtime verification.
            audit_state = "static-only" if fields.get("status") == "static-only" else "audited"
        else:
            fields = {
                "report": None,
                "status": None,
                "verification_level": "unverified",
                "local_records_mentioned": [],
                "blocker_evidence": ["No per-reference audit report exists in the checkout."],
                "report_bytes": 0,
            }
            audit_state = "not-audited"
        rows.append({**item, "audit_state": audit_state, **fields})
    return rows


def current_commit(repo: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def markdown(rows: list[dict[str, object]], repo: Path, catalogue: Path) -> str:
    audited = [r for r in rows if r["audit_state"] == "audited"]
    static_only = [r for r in rows if r["audit_state"] == "static-only"]
    not_audited = [r for r in rows if r["audit_state"] == "not-audited"]
    counts: dict[str, int] = {}
    for row in audited:
        key = str(row.get("status") or "status-not-parsed")
        counts[key] = counts.get(key, 0) + 1
    lines = [
        "# HOPEFX AI Reference Evidence Matrix",
        "",
        f"Generated: `{datetime.now(timezone.utc).isoformat()}`",
        f"Repository: `{repo}`",
        f"Catalogue: `{catalogue}`",
        "",
        "This is a deterministic evidence inventory. `audited` means a substantive per-reference report exists; it does not mean the capability is complete. `static-only` means the checkout/catalogue was inventoried without claiming upstream or runtime verification. `not-audited` means no per-reference report exists.",
        "",
        f"Summary: **{len(rows)} total**, **{len(audited)} substantive reports**, **{len(static_only)} static-only reports**, **{len(not_audited)} reports missing**.",
        "",
        "## Parsed substantive status counts",
        "",
    ]
    if counts:
        lines.extend([f"- `{key}`: {value}" for key, value in sorted(counts.items())])
    else:
        lines.append("- None parsed")
    lines.extend(
        [
            "",
            "## Matrix",
            "",
            "| ID | Reference | Audit state | Status | Verification | Report | Local records mentioned |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for row in rows:
        record_values = row.get("local_records_mentioned")
        records = ", ".join(str(value) for value in record_values) if isinstance(record_values, list) else "—"
        report = f"`{row['report']}`" if row["report"] else "—"
        lines.append(
            f"| {row['id']} | {row['title']} | {row['audit_state']} | {row.get('status') or '—'} | {row.get('verification_level') or 'unverified'} | {report} | {records} |"
        )
    lines.extend(
        [
            "",
            "## Evidence rules",
            "",
            "- Do not upgrade a row from static evidence to runtime readiness without executable tests or canary evidence.",
            "- Do not treat a native analogue as proof of named upstream integration.",
            "- Do not treat configuration, a route, a visual asset, or a mock as provider/runtime proof.",
            "- Keep missing local research records and missing reports as explicit blockers.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--catalogue", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--markdown-out", type=Path, default=None)
    args = parser.parse_args()
    repo = args.repo.resolve()
    reports_dir = (args.reports_dir or repo / "audit").resolve()
    json_out = (args.json_out or repo / "audit" / "reference_evidence_matrix.json").resolve()
    markdown_out = (args.markdown_out or repo / "audit" / "REFERENCE_EVIDENCE_MATRIX.md").resolve()
    catalogue = resolve_catalogue(repo, args.catalogue)
    rows = build_rows(repo, catalogue, reports_dir)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": str(repo),
        "branch": "arena/eeb9ce1b-hopefx-ai-trading",
        "commit": current_commit(repo),
        "total_references": len(rows),
        "audited_reports": sum(r["audit_state"] == "audited" for r in rows),
        "static_only_reports": sum(r["audit_state"] == "static-only" for r in rows),
        "not_audited_reports": sum(r["audit_state"] == "not-audited" for r in rows),
        "report_files_present": sum(r["audit_state"] != "not-audited" for r in rows),
        "json_out": str(json_out),
        "markdown_out": str(markdown_out),
        "rows": rows,
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    markdown_out.write_text(markdown(rows, repo, catalogue), encoding="utf-8")
    print(
        json.dumps(
            {
                k: payload[k]
                for k in (
                    "total_references",
                    "audited_reports",
                    "static_only_reports",
                    "not_audited_reports",
                    "json_out",
                    "markdown_out",
                )
            },
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
