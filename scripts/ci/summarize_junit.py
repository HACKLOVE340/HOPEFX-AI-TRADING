"""Print a privacy-limited diagnostic summary of a pytest JUnit report.

This is not a gate and never decides whether a shard passed. It prints only
case identifiers, not failure messages, captured output, or tracebacks.
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_FAILURES = 80
MAX_IDENTIFIER = 300
MAX_ANNOTATIONS = 20


def _identifier(case: ET.Element) -> str:
    # Pytest embeds parameter values in square brackets; they can be secrets
    # or customer data, so never publish them to a job summary.
    classname = case.get("classname", "?").split("[", 1)[0]
    testname = case.get("name", "?").split("[", 1)[0]
    name = f"{classname}::{testname}"[:MAX_IDENTIFIER]
    return re.sub(r"[^A-Za-z0-9_./:-]", "_", name)


def summarize(path: Path) -> str:
    heading = "### Shard test diagnostics\n\n"
    try:
        root = ET.parse(path).getroot()  # noqa: S314 - local CI-generated pytest report
        if root.tag not in {"testsuite", "testsuites"}:
            raise ValueError("unexpected JUnit root")
    except (OSError, ET.ParseError, ValueError):
        return heading + "UNMEASURED: pytest report missing, incomplete, or unreadable. Inspect job logs.\n"
    cases = root.findall(".//testcase")
    failures = [case for case in cases if case.find("failure") is not None or case.find("error") is not None]
    lines = [heading, f"Reported test cases: {len(cases)}; cases with errors/failures: {len(failures)}.\n\n"]
    if failures:
        lines.extend(f"- `{_identifier(case)}`\n" for case in failures[:MAX_FAILURES])
        if len(failures) > MAX_FAILURES:
            lines.append(f"- {len(failures) - MAX_FAILURES} additional cases omitted; inspect job logs.\n")
    lines.append("\nDiagnostic only; the pytest job result and shard manifest remain authoritative.\n")
    return "".join(lines)


def annotations(summary: str) -> str:
    """Expose bounded, already-sanitized identifiers through Actions annotations.

    Unlike job logs and step summaries, check-run annotations can be read via
    the GitHub API when the hosted log storage is inaccessible. Do not include
    parameters, captured output, exception messages, or tracebacks.
    """
    if "UNMEASURED:" in summary:
        return "::notice title=Shard diagnostics::UNMEASURED: JUnit report unavailable or incomplete.\n"
    identifiers = re.findall(r"(?m)^- `([A-Za-z0-9_./:-]+)`$", summary)
    lines = [f"::notice title=Shard failure identifier::{name}\n" for name in identifiers[:MAX_ANNOTATIONS]]
    if len(identifiers) > MAX_ANNOTATIONS:
        lines.append("::notice title=Shard diagnostics::Additional failure identifiers omitted.\n")
    return "".join(lines)


def main() -> None:
    if len(sys.argv) == 2:
        print(summarize(Path(sys.argv[1])), end="")
    elif len(sys.argv) == 3 and sys.argv[1] == "--annotations":
        print(annotations(summarize(Path(sys.argv[2]))), end="")
    else:
        raise SystemExit("usage: summarize_junit.py [--annotations] REPORT.xml")


if __name__ == "__main__":
    main()
