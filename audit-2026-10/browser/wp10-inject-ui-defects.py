#!/usr/bin/env python3
"""Inject defects into a DISPOSABLE COPY of the WP-10 review surface and prove the
traversal harness goes red for each one.

Discipline (unchanged from the Python injection harnesses):
  * the real file is never touched — every mutation is applied to a copy under
    /tmp/wp10-inject/ and the harness is pointed at it with PROTOTYPE=;
  * each injection weakens a property the harness claims to check, so a mutant
    that survives means the harness is not checking what it says;
  * the expected failing check is named per injection — "it failed somehow" is
    not evidence, "it failed on the counts rule" is.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

#: Where the defective copies live. Derived, not hard-coded, so the script does
#: not carry a machine-specific path and stays honest about temporary storage.
TMP = Path(tempfile.gettempdir())


def _temp(name: str):
    return TMP / name


SRC = Path(__file__).resolve().parents[2] / "docs/audit/prototypes/WP-10-saved-views/saved-views.html"
SANDBOX = _temp("wp10-inject")


HARNESS = Path(__file__).resolve().parent / "wp10-traverse.mjs"

INJECTIONS = [
    (
        # the helper is what every scene's counts line comes from, so mutating it
        # reaches the filtered and view-applied scenes both — an anchor inside one
        # scene would only prove that scene
        "counts rule: the page is one slice of the set the totals describe",
        "const countsLine = (r)=> `${r.count} shown · <b>${r.total}</b> match this scope · <b>${r.total_unfiltered}</b> in the account`;",
        "const countsLine = (r)=> `${r.count} shown · <b>${ALL_ORDERS.length}</b> match this scope · <b>${r.total_unfiltered}</b> in the account`;",
        "the filtered counts line's three numbers all come from one scope",
    ),
    (
        "empty state claims the account is empty",
        "<p><b>0 orders match this filter.</b></p>",
        "<p><b>No orders. The account is empty.</b></p>",
        "0-match says it is a filter, not an empty account",
    ),
    (
        "unavailable prints a numeric zero",
        "count not measured — the saved-view store could not be read",
        "0 orders — count unavailable",
        "unavailable prints no number",
    ),
    (
        "unavailable claims the orders are absent",
        "count not measured — the saved-view store could not be read",
        "no orders to show",
        "unavailable never claims the orders are absent",
    ),
    (
        "loading prints a zero next to the spinner",
        "count not measured yet — the read is in flight",
        "0 shown · 0 match this scope · 0 in the account",
        "loading prints no number",
    ),
    (
        "explicit filter silently loses to the saved view",
        "const effective = view ? {...view.filters, ...filters} : {...filters};",
        "const effective = view ? {...filters, ...view.filters} : {...filters};",
        "the explicit filter, not the view, decides the rows",
    ),
    (
        "escape no longer closes the modal",
        "(e)=>{ if (e.key === 'Escape'){ e.preventDefault(); closeModal(); } }",
        "(e)=>{ if (e.key === 'Escape'){ e.preventDefault(); } }",
        "escape closes the modal",
    ),
    (
        "promax loses its own row height",
        'html[data-density="promax"]{ --row:var(--row-promax);',
        'html[data-density="promax"]{ --row:var(--row-ultra);',
        "promax rows are 40px",
    ),
    (
        "export reports every scene as opened",
        "scenes_opened:opened, scenes_not_opened_count: all.length - opened.length,",
        "scenes_opened:all, scenes_not_opened_count: 0,",
        "a fresh session exports exactly the 3 opened",
    ),
    (
        "conflict names no code",
        "revision_conflict: this view is at revision <b>3</b>, not 2;",
        "someone else changed this view; it is at revision <b>3</b>, not 2;",
        "conflict names its code",
    ),
    (
        "a foreign id becomes a claim of absence",
        "belongs to this account; that is not a claim it does not exist.",
        "does not exist in this account.",
        "a foreign id never becomes a claim of absence",
    ),
    (
        "the review toggle floats back over the blotter",
        """#revToggle{display:none}
body.rev-collapsed #revToggle{display:block;position:fixed;right:0;top:50%;
  transform:translateY(-50%);z-index:60;writing-mode:vertical-rl;letter-spacing:.06em;
  border-radius:10px 0 0 10px;padding:12px 7px}
body.rev-collapsed .shell{padding-right:36px}""",
        "#revToggle{display:block;position:fixed;right:10px;bottom:10px;z-index:60}",
        [
            "the toggle never covers the blotter",
            "the toggle never sits over the content box",
            "the collapsed state reserves the toggle's strip",
            "the toggle never covers the panel's own body",
            "the toggle disappears again once the panel is back",
        ],
    ),
    (
        "the panel says it is open while it is hidden",
        "aside#review.collapsed{display:none}",
        "aside#review.collapsed{visibility:hidden;position:absolute}",
        "collapsing hides the panel",
    ),
    (
        "an unmeasured value leaks into the DOM",
        "const countsLine = (r)=>",
        "const countsLine = (r)=> `stamp ${r.settled_at} · ` +",
        "no scene renders an unmeasured value",
    ),
    (
        "the surface reaches for a font over the network",
        "<style>",
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">\n<style>',
        "no off-file requests",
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
        ["node", str(HARNESS), str(out_json), str(_temp("wp10-inject-shots"))],
        capture_output=True,
        text=True,
        env=env,
        cwd="audit-2026-10/browser",
        timeout=600,
        check=False,
    )
    try:
        return json.loads(Path(out_json).read_text()), proc.stdout
    except Exception:
        return None, proc.stdout + proc.stderr


def main():
    SANDBOX.mkdir(parents=True, exist_ok=True)
    base = SRC.read_text()
    target = SANDBOX / "saved-views.html"

    # baseline: the untouched copy must pass, or the injections prove nothing
    target.write_text(base)
    res, log = run(target, _temp("wp10-inject-baseline.json"))
    if res is None or res.get("verdict") != "PASS":
        print("BASELINE IS NOT GREEN — the injections would prove nothing")
        print(log[-2000:])
        return 2
    print(f"baseline on the copy: {res['verdict']} {res['checks_run']}/{res['checks_run']}")

    summary = {
        "harness": str(HARNESS.relative_to(Path(__file__).resolve().parents[2])),
        "prototype": str(SRC.relative_to(Path(__file__).resolve().parents[2])),
        "at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "control_script": "audit-2026-10/browser/wp10-inject-ui-defects.py",
        "baseline": {"verdict": res["verdict"], "checks_run": res["checks_run"]},
        "injections": [],
        "survived": [],
    }
    bad = []
    for i, (label, old, new, expected) in enumerate(INJECTIONS, 1):
        if base.count(old) != 1:
            bad.append(label)
            summary["injections"].append(
                {"label": label, "expected": expected, "result": f"ANCHOR MISS ({base.count(old)}x)"}
            )
            print(f"[{i:2}] ANCHOR MISS ({base.count(old)}x)  {label}")
            continue
        target.write_text(base.replace(old, new))
        res, log = run(target, _temp(f"wp10-inject-{i}.json"))
        if res is None:
            bad.append(label)
            summary["survived"].append(label)
            summary["injections"].append(
                {"label": label, "expected": expected, "result": "HARNESS DIED", "failures": []}
            )
            print(f"[{i:2}] HARNESS DIED                  {label}\n{log[-500:]}")
            continue
        names = res.get("failure_names", [])
        want = [expected] if isinstance(expected, str) else expected
        failed = res.get("failures", [])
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

    target.write_text(base)
    summary["injected"] = len(INJECTIONS)
    summary["survived"] = bad
    summary["bad"] = len(bad)
    summary["verdict"] = "PASS" if not bad else "FAIL"
    # the evidence file WP-12 keeps beside its traversal, same convention
    ev = Path(__file__).resolve().parents[1] / "design" / "wp10-prototype-traverse-injected.json"
    ev.write_text(json.dumps(summary, indent=2))
    print(f"\ninjected {len(INJECTIONS)} defects, survived {len(bad)}, bad: {len(bad)}")
    print(f"evidence: {ev.relative_to(Path(__file__).resolve().parents[2])}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
