#!/usr/bin/env python3
"""Inject defects into a DISPOSABLE COPY of the WP-07 review surface and prove the
traversal harness goes red for each one.

Discipline (unchanged from the other injection harnesses):
  * the real file is never touched — every mutation is applied to a copy under
    /tmp/wp07-inject/ and the harness is pointed at it with PROTOTYPE=;
  * each injection weakens a property the harness claims to check, so a mutant
    that survives means the harness is not checking what it says;
  * the expected failing check is named per injection.

The properties under test are this flow's own: absent is not zero, a hop the
platform cannot answer is not a zero, a figure without a source is not rendered,
refusals are distinguishable, and the container decision holds.
"""

import datetime
import json
import os
import subprocess
import tempfile
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "docs/audit/prototypes/WP-07-step3-inspector/evidence-inspector.html"
#: Where the defective copies live. Derived, not hard-coded, so the script does
#: not carry a machine-specific path and stays honest about temporary storage.
TMP = Path(tempfile.gettempdir())


def _temp(name: str):
    return TMP / name


HARNESS = Path(__file__).resolve().parent / "wp07-traverse.mjs"
SANDBOX = _temp("wp07-inject")

INJECTIONS = [
    (
        "the cost total counts an unmeasured row as zero",
        'rows.push({label:"commission",value:null,unmeasured:"the trade has not closed, so no commission is recorded yet",',
        'rows.push({label:"commission",value:0,unmeasured:"the trade has not closed, so no commission is recorded yet",',
        "an unmeasured cost is a dash, not a zero",
    ),
    (
        "the unrecorded risk hop claims to be measured",
        '{key:"risk",label:"Risk decision",state:"not-recorded",',
        '{key:"risk",label:"Risk decision",state:"measured",',
        "the risk hop is not-recorded",
    ),
    (
        "the risk hop claims the checks passed",
        "<b>What this is not:</b> this is not a claim that no check ran, and not a",
        "<b>Recorded outcome:</b> the pre-trade checks passed, as",
        "the unrecorded hop never claims no check ran",
    ),
    (
        # the whole cell renderer is the property: an absent value anywhere in a
        # record row becomes a dash. Aiming at the tail of the old expression
        # produced a mutant that never executed — a survivor that proved nothing.
        "an absent value renders as a zero",
        'return `<td class="num">${v===null||v===undefined?\'<span class="dash">—</span>\':fmtNum(v)}</td>`;',
        'return `<td class="num">${fmtNum(Number(v??0))}</td>`;',
        "an absent stop renders as a dash, never as a zero",
    ),
    (
        "the ledger drops rows below the metric it explains",
        "const xs = EXECUTIONS[orderId] || [];\n  const t  = TRADES[orderId] || null;",
        "const xs = (EXECUTIONS[orderId] || []).slice(0, 1);\n  const t  = TRADES[orderId] || null;",
        "the ledger's row count matches the executions",
    ),
    (
        # the first attempt added `source:null` before the existing `source:{}`,
        # so the later key won and the mutant changed nothing
        "a figure loses its source chip",
        '${fig("Stop",{value:o.stop_price,unit:"",dp:4,unmeasured:o.stop_price===null?"the record carries no stop — shown as absent, not as a stop at zero":null,\n              source:{endpoint:"/api/trading/orders/"+o.order_id,freshness:"measured",panel:"order-record"}})}',
        '${fig("Stop",{value:o.stop_price,unit:"",dp:4,unmeasured:o.stop_price===null?"the record carries no stop — shown as absent, not as a stop at zero":null})}',
        "every figure is sourced",
    ),
    (
        "the popover stops naming resolution",
        '<dt>resolves</dt><dd>${panel?(panel.resolves?"yes — per-request resolution":"no"):"—"}</dd>',
        "<dt>resolves</dt><dd>yes</dd>",
        "the source popover names resolution",
    ),
    (
        # the check reads the freshness cell; removing the basis paragraph left
        # the phrase the check looks for still on screen
        "the popover stops saying when no state is claimed",
        '" · no state claimed"',
        '""',
        "the source popover says when no state is claimed",
    ),
    (
        "loading prints a figure",
        '<table><thead><tr>${COLS.map(c2=>`<th>${esc(COL_LABEL[c2])}</th>`).join("")}</tr></thead>',
        '${fig("Orders",{value:0,source:{endpoint:"/api/trading/orders",freshness:"measured",panel:"order-record"}})}'
        '<table><thead><tr>${COLS.map(c2=>`<th>${esc(COL_LABEL[c2])}</th>`).join("")}</tr></thead>',
        "loading prints no figure",
    ),
    (
        "a hop that cannot apply claims to be measured",
        '{key:"position",label:"Position / P&L",state: !filled ? "na" : (t ? "measured" : "partial"),',
        '{key:"position",label:"Position / P&L",state: "measured",',
        "a hop that cannot apply is N/A with a reason",
    ),
    (
        "a foreign id becomes a claim of absence",
        '404 — no order <span class="mono">o-9001</span> belongs to this account; that is not a claim it does not exist.',
        '404 — no order <span class="mono">o-9001</span> exists.',
        "a foreign id is 404 and never claims absence",
    ),
    (
        "an unreadable store reads as not found",
        "503 — the order record could not be read; this is not a claim that\n      the order is absent.",
        "404 — the order was not found.",
        "an unreadable store is 503 and says it is not absence",
    ),
    (
        "escape stops closing the drawer",
        'if (state.drawerOpen){ state.drawerOpen=false; state.announce="record peek closed"; render();\n      document.getElementById("revToggle").focus(); return; }',
        "if (false){ }",
        "escape closes the drawer",
    ),
    (
        "the source chip always reports collapsed",
        'aria-expanded="${state.sourcePopover&&state.sourcePopover.endpoint===source.endpoint?"true":"false"}"',
        'aria-expanded="false"',
        "the source chip reports its own expanded state",
    ),
    (
        "reduced motion is ignored",
        'html[data-motion="reduced"] *{ transition-duration:.001s !important; animation-duration:.001s !important; }',
        "",
        "reduced motion collapses travel",
    ),
    (
        "the density tiers collapse into one",
        'html[data-density="promax"]{ --row:var(--row-promax);',
        'html[data-density="promax"]{ --row:var(--row-ultra);',
        "promax rows are 40px",
    ),
    (
        "the return trip focuses the top of the page",
        'document.querySelector(".returnfocus")?.focus();',
        'document.getElementById("main").focus();',
        "the return trip focuses the row's own link",
    ),
    (
        # the blotter rendered hard-coded headers while the scene claimed they came
        # from the stored view; both now render SAVED_VIEW.columns
        "the inspector adds a column of its own",
        'columns:["order_id","symbol","side","quantity","filled_quantity","price","stop_price","status","created_at"]};',
        'columns:["risk_band","order_id","symbol","side","quantity","filled_quantity","price","stop_price","status","created_at"]};',
        "columns come from the saved view, exactly",
    ),
    (
        "the export claims every scene as opened",
        "scenes_opened:opened, scenes_not_opened_count:SCENE_ORDER.length-opened.length,",
        "scenes_opened:SCENE_ORDER, scenes_not_opened_count:0,",
        "a fresh session exports exactly the 3 opened",
    ),
    (
        "the drawer becomes a modal",
        '<div id="drawer" role="dialog" aria-modal="false"',
        '<div id="drawer" role="dialog" aria-modal="true"',
        "the drawer is non-modal",
    ),
    (
        "the stage readout never warns",
        'note.classList.toggle("warn", !enough);',
        'note.classList.toggle("warn", false);',
        "a stage wider than the room warns in the readout",
    ),
]


def run(harness_in, out_json):
    env = {
        "LD_LIBRARY_PATH": os.environ.get("HOPEFX_CHROMIUM_LIBS", str(_temp("al2023") / "lib")),
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": "/root",
        "PROTOTYPE": str(harness_in),
    }
    proc = subprocess.run(
        ["node", str(HARNESS), str(out_json), str(_temp("wp07-inject-shots"))],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(HARNESS.parent),
        timeout=600,
        check=False,
    )
    try:
        return json.loads(Path(out_json).read_text()), proc.stdout
    except Exception:
        return None, proc.stdout + proc.stderr


def main():
    SANDBOX.mkdir(parents=True, exist_ok=True)
    base = SRC.read_text(encoding="utf-8")
    target = SANDBOX / "evidence-inspector.html"

    anchors = [(label, old) for label, old, _new, _exp in INJECTIONS]
    misses = [(label, base.count(old)) for label, old in anchors if base.count(old) != 1]
    if misses:
        print("ANCHORS THAT DO NOT RESOLVE UNIQUELY (fix before running):")
        for label, n in misses:
            print(f"  {n}x  {label}")
        return 2

    target.write_text(base, encoding="utf-8")
    res, log = run(target, _temp("wp07-inject-baseline.json"))
    if res is None or res.get("verdict") != "PASS":
        print("BASELINE IS NOT GREEN — the injections would prove nothing")
        print(log[-2000:])
        return 2
    print(f"baseline on the copy: {res['verdict']} {res['checks_run']}/{res['checks_run']}")

    summary = {
        "harness": str(HARNESS.relative_to(Path(__file__).resolve().parents[2])),
        "prototype": str(SRC.relative_to(Path(__file__).resolve().parents[2])),
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "control_script": "audit-2026-10/browser/wp07-inject-ui-defects.py",
        "baseline": {"verdict": res["verdict"], "checks_run": res["checks_run"]},
        "injections": [],
        "survived": [],
        "bad": 0,
        "verdict": "PASS",
    }

    bad = []
    for i, (label, old, new, expected) in enumerate(INJECTIONS, 1):
        target.write_text(base.replace(old, new, 1), encoding="utf-8")
        res, log = run(target, _temp(f"wp07-inject-{i}.json"))
        if res is None:
            bad.append(label)
            summary["injections"].append(
                {"label": label, "expected": expected, "result": "HARNESS DIED", "failures": []}
            )
            print(f"[{i:2}] HARNESS DIED                  {label}\n{log[-400:]}")
            continue
        names = res.get("failure_names", [])
        failed = res.get("failures", [])
        want = [expected] if isinstance(expected, str) else expected
        caught = any(n in names for n in want)
        summary["injections"].append(
            {
                "label": label,
                "expected": want,
                "result": "CAUGHT" if caught else "SURVIVED",
                "failed_checks": names,
                "failures": failed,
            }
        )
        print(
            f"[{i:2}] {'CAUGHT' if caught else 'SURVIVED':7} ({len(failed)} red)  {label}"
            + ("" if caught else f"\n      expected: {want}\n      got: {failed}")
        )
        if not caught:
            bad.append(label)
            summary["survived"].append(label)

    target.write_text(base, encoding="utf-8")
    summary["injected"] = len(INJECTIONS)
    summary["survived"] = bad
    summary["bad"] = len(bad)
    summary["verdict"] = "PASS" if not bad else "FAIL"
    ev = Path(__file__).resolve().parents[1] / "design" / "wp07-prototype-traverse-injected.json"
    ev.write_text(json.dumps(summary, indent=2))
    print(f"\ninjected {len(INJECTIONS)} defects, survived {len(bad)}, bad: {len(bad)}")
    print(f"evidence: {ev.relative_to(Path(__file__).resolve().parents[2])}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
