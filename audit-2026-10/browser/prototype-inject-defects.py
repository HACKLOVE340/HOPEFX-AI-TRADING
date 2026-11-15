#!/usr/bin/env python3
"""Deliberate-defect control for the WP-12 prototype traversal.

  python audit-2026-10/browser/prototype-inject-defects.py

A control that cannot fail is not a control, so the traversal's own gate is
measured against disposable copies carrying the defects it claims to detect.
**One defect at a time**, to a fresh copy, with the check that must go red named
per defect — "it failed somehow" is not evidence, and two defects mapping to one
failure would let one of them survive unnoticed. That is the same discipline
`wp07-inject-ui-defects.py` and `wp10-inject-ui-defects.py` use, and this file
adopts their **evidence shape** as well, which it did not before: the artifact is
the *control's* verdict (`injected`, `survived`, `verdict`).

Why that mattered: this round used to leave behind only the defective copy's own
traversal result — `verdict: FAIL`, `failures: [...9]`. Every other injected round
in the repository records whether the *instrument* noticed, so the running
platform's review page showed WP-12's deliberate-failure run as a failing run: a
control reading as an outage. The page now classifies an artifact that states its
own injected/survived accounting as a control, and this file now states it.

The real prototype is never touched: every mutation goes to a copy under /tmp and
the harness is pointed at it with PROTOTYPE=.
"""

from __future__ import annotations

import json
import subprocess
import os
import tempfile
import sys
from datetime import UTC, datetime
from pathlib import Path


#: Where the defective copies live. Derived, not hard-coded, so the script does
#: not carry a machine-specific path and stays lint-clean about temp usage.
TMP = Path(tempfile.gettempdir())


def _temp(name: str) -> Path:
    return TMP / name


ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs/audit/prototypes/WP-12-alert-to-incident/alert-to-incident.html"
HARNESS = Path(__file__).resolve().parent / "prototype-traverse.mjs"
SANDBOX = _temp("proto-injected")
EVIDENCE = ROOT / "audit-2026-10" / "design" / "wp12-prototype-traverse-injected.json"

#: (label, old, new, [check names that must go red], {occurrences: n} when one defect
#: necessarily mutates the same template in more than one place)
INJECTIONS: list[tuple[str, str, str, list[str], dict]] = [
    (
        "row double-fire: the guard removed, so a button click renders twice",
        '      if (el.tagName === "TR" && e.target.closest("button")) return;',
        "",
        ["a row button click renders once"],
        {},
    ),
    (
        "wrapping rows: auto table layout, no nowrap/ellipsis",
        "main table { width:100%; border-collapse:collapse; font-size:var(--row-type); table-layout:fixed; }",
        "main table { width:100%; border-collapse:collapse; font-size:var(--row-type); }",
        ["ultra rows are 28px", "no viewport scrolls horizontally"],
        {},
    ),
    (
        "the hard-coded scene list: the export claims every scene was opened",
        """    scenes_opened: SCENES.filter(x => S.visited.has(x)),
    scenes_not_opened: SCENES.filter(x => !S.visited.has(x)),""",
        """    scenes_opened: SCENES,
    scenes_not_opened: [],""",
        ["export reports the 3 scenes opened", "export names the 7 not opened"],
        {},
    ),
    (
        # Both list tables share this cell template, so the mutation lands twice —
        # one defect, two occurrences. Requiring exactly one occurrence (as the
        # single-anchor injections do) reported this as an ANCHOR MISS the first
        # time the round ran.
        "a leaked `undefined` in a cell (both tables share the template)",
        '<td class="muted" title="${esc(r.detail)}">${esc(r.detail)}</td>',
        '<td class="muted" title="${esc(r.detail)}">${esc(r.detail)} undefined</td>',
        ["no scene renders an unmeasured value"],
        {"occurrences": 2},
    ),
    (
        # This injection used to expect the horizontal-scroll check to go red, and
        # it SURVIVED: with `table-layout:fixed` and `overflow:hidden` cells, the
        # un-hidden columns are squeezed and clipped, so nothing scrolls. The
        # responsive rule is now measured directly (are the secondary columns
        # hidden at 375 and visible at 1440), which is the property the rule
        # actually exists for.
        "the responsive column rule removed, so the narrow viewport shows clipped columns",
        """  @media (max-width: 560px) {
    main .col-rule, main .col-when { display:none; }
    main th.w-sev { width:96px; }
    main th.w-act { width:84px; }
  }""",
        "",
        ["the narrow viewport hides the secondary columns"],
        {},
    ),
    (
        "two-line rows (the pre-fix grid): the secondary identifier back inside the row",
        '<td class="col-rule" title="rule ${esc(r.rule_id)}">${esc(r.rule_name)}</td>',
        '<td class="col-rule" title="rule ${esc(r.rule_id)}">${esc(r.rule_name)}'
        '<div class="muted mono" style="font-size:10px">${esc(r.rule_id)}</div></td>',
        ["ultra rows are 28px"],
        {},
    ),
    (
        "the pre-fix review opener: parked over the product frame",
        """                padding:6px 10px; cursor:pointer; font:12px ui-monospace, monospace;
                display:none; }""",
        """                padding:6px 10px; cursor:pointer; font:12px ui-monospace, monospace; right:352px; }""",
        [
            "the review opener is hidden while the panel is open",
            "the identity chip stays inside the product frame",
        ],
        {},
    ),
]


def run(prototype: Path, out_json: Path) -> tuple[dict | None, str]:
    """Run the traversal against `prototype`; return (parsed result, log)."""
    env = {
        "LD_LIBRARY_PATH": os.environ.get("HOPEFX_CHROMIUM_LIBS", str(_temp("al2023") / "lib")),
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": str(Path.home()),
        "PROTOTYPE": str(prototype),
    }
    proc = subprocess.run(
        ["node", str(HARNESS), str(out_json), str(_temp("proto-injected-shots"))],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(HARNESS.parent),
        timeout=900,
        check=False,
    )
    try:
        return json.loads(out_json.read_text()), proc.stdout + proc.stderr
    except (OSError, ValueError):
        return None, proc.stdout + proc.stderr


def main() -> int:
    SANDBOX.mkdir(parents=True, exist_ok=True)
    base = SRC.read_text(encoding="utf-8")

    # Baseline: the untouched copy must pass, or the injections prove nothing.
    clean = SANDBOX / "baseline.html"
    clean.write_text(base, encoding="utf-8")
    result, log = run(clean, Path(_temp("wp12-inject-baseline.json")))
    if result is None or result.get("verdict") != "PASS":
        print("BASELINE IS NOT GREEN — the injections would prove nothing")
        print((log or "")[-2000:])
        return 2
    print(f"baseline on the copy: {result['verdict']} {result.get('checks_run')} checks")

    summary: dict = {
        "harness": str(HARNESS.relative_to(ROOT)),
        "prototype": str(SRC.relative_to(ROOT)),
        "at": datetime.now(UTC).isoformat(),
        "control_script": "audit-2026-10/browser/prototype-inject-defects.py",
        "baseline": {"verdict": result["verdict"], "checks_run": result.get("checks_run")},
        "injections": [],
        "survived": [],
    }
    bad: list[str] = []
    for index, (label, old, new, expected, options) in enumerate(INJECTIONS, 1):
        want_occurrences = int(options.get("occurrences", 1))
        hits = base.count(old)
        if hits != want_occurrences:
            print(f"[{index:2}] ANCHOR MISS ({hits}x, wanted {want_occurrences}x)  {label}")
            bad.append(label)
            summary["injections"].append(
                {"label": label, "expected": expected, "result": f"ANCHOR MISS ({hits}x, wanted {want_occurrences}x)"}
            )
            continue
        slug = f"one-{index}.html"
        mutant = SANDBOX / slug
        mutant.write_text(base.replace(old, new), encoding="utf-8")
        result, log = run(mutant, Path(_temp(f"wp12-inject-{index}.json")))
        if result is None:
            print(f"[{index:2}] HARNESS DIED                  {label}")
            bad.append(label)
            summary["survived"].append(label)
            summary["injections"].append({"label": label, "expected": expected, "result": "HARNESS DIED"})
            continue
        names = result.get("failure_names", [])
        failures = result.get("failures", [])
        caught = any(name in names for name in expected)
        summary["injections"].append(
            {
                "label": label,
                "expected": expected,
                "result": "CAUGHT" if caught else "SURVIVED",
                "failed_checks": names,
                "failures": failures,
            }
        )
        print(
            f"[{index:2}] {'CAUGHT' if caught else 'SURVIVED':7} ({len(failures)} red)  {label}"
            + ("" if caught else f"\n      expected one of: {expected}\n      got: {names}")
        )
        if not caught:
            bad.append(label)
            summary["survived"].append(label)
        mutant.unlink(missing_ok=True)

    summary["injected"] = len(INJECTIONS)
    summary["survived"] = bad
    summary["bad"] = len(bad)
    summary["verdict"] = "PASS" if not bad else "FAIL"
    EVIDENCE.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"\ninjected {len(INJECTIONS)} defects, survived {len(bad)}, bad: {len(bad)}")
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
