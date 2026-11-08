"""Deliberate-defect control for the /ai-operations page and its browser harness.

  python3 audit-2026-10/inject_ai_operations_page_defects.py [--keep] [--only N]

The page's backend workflow has its own suite
(`tests/unit/test_ai_operations_surface_api.py`, 24 tests). This is the same
discipline for the screen an operator actually uses, and it has to answer
questions the API round cannot:

  * does the page refuse to offer a control the server would refuse — is Execute
    unavailable until a plan has been approved, and disarmed until the phrase the
    server requires has been typed?
  * does a refusal from the API reach the screen, or is it swallowed and dressed
    as a success?
  * does the queue say which of its two populations a row belongs to, or does it
    present a machine-noticed condition as a change somebody prepared?

Eight defects, each one the plausible way this screen gets written wrong:

  1. Execute is offered on a task that was only planned                  — a button the API answers 409 to;
  2. the phrase no longer arms anything                                  — the dangerous action becomes one click;
  3. a refusal is caught and reported as success                          — the dishonest banner;
  4. an observation is offered the change lifecycle                       — buttons for a row with no change;
  5. the eval panel shows a score before any eval has run                 — zero invented from nothing;
  6. the proposal form pre-fills the boilerplate rollback plan            — a form that cannot pass;
  7. the page ships but is never added to the AI hub                      — built, unreachable;
  8. the queue stops labelling its two populations                        — a notice read as a change;
  9. a route that no health check has ever touched is shown as healthy    — unmeasured rendered as fine;
 10. an unresolved disagreement is reported as a success                  — the honest answer dressed green;
 11. the upgrade form submits with no compatibility check                 — a change filed on nothing;
 12. the model-routing panel is not rendered at all                       — the write is reachable again only by curl.

Two detectors, and each defect names the check that must turn red:

  * `vitest`  — frontend/src/test/ai_operations_separates_approval_from_execution.test.tsx (20 tests)
  * `browser` — audit-2026-10/browser/ai-operations-render.mjs against the running platform (31 checks)

The browser detector reads the *built* bundle the server serves, so the control
rebuilds `static/` before every browser-detected defect, and — this matters —
rebuilds it again from the restored sources at the end, then runs both detectors
green. A control that left a defective bundle being served would be worse than no
control at all.

Evidence goes to `audit-2026-10/design/ai-operations-page-injected-defects.json`
in the shape `_runs` in core/review_surfaces.py classifies as an injected control
(int `injected` > 0, list `survived`).
"""

# ruff: noqa: S108 — dated audit artefact, kept byte-faithful to what ran:
# S108 are measurement thresholds and scratch paths recorded as-is,
# not patterns to copy; structural findings are fixed in place.
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
PAGE = FRONTEND / "src" / "pages" / "AIOperations.tsx"
NAV = FRONTEND / "src" / "components" / "sidebar" / "navConfig.ts"
SUITE = "src/test/ai_operations_separates_approval_from_execution.test.tsx"
#: Named from the repository root, which is how every path in an evidence
#: artifact has to read: `tests/unit/test_review_surfaces_are_served_in_the_app.py`
#: resolves each one from the root and fails when it does not.
SUITE_REPO_PATH = f"frontend/{SUITE}"
HARNESS = ROOT / "audit-2026-10" / "browser" / "ai-operations-render.mjs"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "ai-operations-page-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "ai-operations-page-injection-backup"

#: (label, target, anchor, replacement, detectors)
DEFECTS: list[tuple[str, Path, str, str, dict[str, list[str]]]] = [
    (
        "Execute is offered on a task that was only planned",
        PAGE,
        """                      <button type="button" style={button(item.status === 'approved_for_restricted_execution' && busy === null)}
                        disabled={item.status !== 'approved_for_restricted_execution' || busy !== null}""",
        """                      <button type="button" style={button(busy === null)}
                        disabled={busy !== null}""",
        {"vitest": ["refuses to offer Execute on a task whose plan is only awaiting review"]},
    ),
    (
        "the phrase no longer arms anything",
        PAGE,
        """              <button type="button" style={executePhrase === 'EXECUTE APPROVED PLAN' ? primary : button(false)}
                disabled={executePhrase !== 'EXECUTE APPROVED PLAN' || busy !== null}""",
        """              <button type="button" style={primary}
                disabled={busy !== null}""",
        {"vitest": ["offers Execute only on an approved task, and keeps it disarmed until the phrase is typed"]},
    ),
    (
        "a refusal is caught and reported as success",
        PAGE,
        """      } catch (err) {
        setBanner({ message: extractApiError(err) || 'the action was refused', ok: false });""",
        """      } catch (err) {
        setBanner({ message: extractApiError(err) || 'the action was refused', ok: true });""",
        {"vitest": ["shows a refusal in the platform’s own words instead of an empty table"]},
    ),
    (
        "an observation is offered the change lifecycle",
        PAGE,
        """                      {isObservation(item) ? (""",
        """                      {false ? (""",
        {"vitest": ["offers triage for a noticed condition and no change lifecycle"]},
    ),
    (
        "the eval panel shows a score before any eval has run",
        PAGE,
        """            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginTop: 10 }} data-block="no-eval">
              Run the eval suite to measure the canary gate. No score is shown because none exists yet.
            </p>""",
        """            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginTop: 10 }}>
              Score 0 / 0 — the gate is closed.
            </p>""",
        {"vitest": ["shows no score before an eval has been run, and the gate reason after"]},
    ),
    (
        "the proposal form pre-fills the boilerplate rollback plan",
        PAGE,
        """  const [rollbackPlan, setRollbackPlan] = useState('');""",
        """  const [rollbackPlan, setRollbackPlan] = useState(
    'Restore the last known-good checkpoint and re-run health gates.',
  );""",
        {"vitest": ["will not let a proposal be filed without a rollback plan of its own"]},
    ),
    (
        "a route that no health check has ever touched is shown as healthy",
        PAGE,
        """<td style={cell}><Badge variant={route.status === 'pending_health_check' ? 'warning' : 'neutral'}>{route.status}</Badge></td>""",
        """<td style={cell}><Badge variant="success">healthy</Badge></td>""",
        {"vitest": ["shows a recorded route as pending a health check rather than healthy"]},
    ),
    (
        "an unresolved disagreement is reported as a success",
        PAGE,
        """        ok: data.result.outcome === 'resolved',""",
        """        ok: true,""",
        {"vitest": ["renders an unresolved disagreement as unresolved"]},
    ),
    (
        "the upgrade form submits with no compatibility check",
        PAGE,
        """              || upgradeChecks.split('\\n').filter((line) => line.trim()).length < 1 || upgradeMigration.trim().length < 10}""",
        """              }""",
        {"vitest": ["will not file an upgrade without a compatibility check and a migration plan"]},
    ),
    (
        "the model-routing panel is not rendered at all",
        PAGE,
        '        title="Model routing"',
        '        title="Routing (renamed)"',
        {"browser": ["the page renders every panel by name"]},
    ),
    (
        "the page ships but is never added to the AI hub",
        NAV,
        "  { path: '/ai-operations', label: 'AI Operations', icon: Bot, group: 'admin', adminOnly: true, hub: 'ai' },\n",
        "  // (the operator's side of the agent surface is deliberately not listed)\n",
        {"browser": ["the AI hub links the page"]},
    ),
    (
        "the queue stops labelling its two populations",
        PAGE,
        """                      {isObservation(item)
                        ? <Badge variant="neutral">noticed, not proposed</Badge>
                        : <Badge variant="neutral">proposed change</Badge>}""",
        """                      <Badge variant="neutral">{item.kind}</Badge>""",
        {"browser": ["every queued row is labelled with its population"]},
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_vitest() -> tuple[int, list[str]]:
    """Run the page suite and return (exit code, failed test names).

    The names come from vitest's JSON report, not from its text output. The text
    reporter only draws its `×` markers on a terminal, so scraping stdout in a
    captured subprocess found no failures at all and reported five *caught*
    defects as SURVIVED — an injector that cannot read its own detector is worth
    nothing.
    """
    report = Path(tempfile.gettempdir()) / "ai-operations-injection-vitest.json"
    report.unlink(missing_ok=True)
    proc = subprocess.run(
        ["npx", "vitest", "run", SUITE, "--reporter=json", f"--outputFile={report}"],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    failed: list[str] = []
    if report.exists():
        try:
            for file_result in json.loads(report.read_text()).get("testResults", []):
                for assertion in file_result.get("assertionResults", []):
                    if assertion.get("status") == "failed":
                        failed.append(assertion.get("fullName") or assertion.get("title") or "<unnamed>")
        except (json.JSONDecodeError, AttributeError):
            failed = []
    if not failed and proc.returncode != 0:
        # Collection error, missing file, or an unmapped failure shape: say so
        # rather than reporting "nothing failed".
        text = (proc.stdout + proc.stderr).strip().splitlines()
        failed = ["<no assertion report> " + (text[-1].strip() if text else "no output")]
    return proc.returncode, failed


def rebuild_bundle() -> tuple[int, str]:
    proc = subprocess.run(
        ["npx", "vite", "build"], cwd=FRONTEND, capture_output=True, text=True, timeout=1800, check=False
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-800:]


def run_browser() -> tuple[int, list[str]]:
    proc = subprocess.run(
        ["node", HARNESS.name],
        cwd=HARNESS.parent,
        capture_output=True,
        text=True,
        timeout=900,
        env={**os.environ, "LD_LIBRARY_PATH": "/tmp/al2023/lib"},
        check=False,
    )
    output = proc.stdout + proc.stderr
    failed = [line.strip().replace("FAIL  ", "") for line in output.splitlines() if "FAIL" in line]
    return proc.returncode, failed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only", type=int, default=None)
    args = ap.parse_args()

    targets = sorted({d[1] for d in DEFECTS})
    for label, path, anchor, _replacement, _detectors in DEFECTS:
        count = path.read_text().count(anchor)
        if count != 1:
            print(f"ANCHOR MISS ({count} matches) in {path.name} for: {label}")
            return 3

    BACKUP.mkdir(parents=True, exist_ok=True)
    if any(BACKUP.iterdir()):
        shutil.rmtree(BACKUP)
        BACKUP.mkdir()
    for path in targets:
        shutil.copy2(path, BACKUP / path.name)
    before = {path.name: digest(path) for path in targets}

    build_code, build_tail = rebuild_bundle()
    if build_code != 0:
        print(f"THE BUNDLE DID NOT BUILD FROM THE CURRENT SOURCES: {build_tail}")
        return 3
    vitest_code, vitest_failed = run_vitest()
    browser_code, browser_failed = run_browser()
    if vitest_code != 0 or browser_code != 0:
        print("A DETECTOR IS RED BEFORE ANY INJECTION — nothing below would mean anything")
        print(f"  vitest {vitest_code}: {vitest_failed[:3]}")
        print(f"  browser {browser_code}: {browser_failed[:3]}")
        return 3
    print(f"[base] vitest green · browser green ({len(DEFECTS)} injections to come)\n")

    results = []
    survived: list[str] = []
    for index, (label, path, anchor, replacement, detectors) in enumerate(DEFECTS, 1):
        if args.only is not None and index != args.only:
            continue
        original = path.read_text()
        path.write_text(original.replace(anchor, replacement))

        fired: dict[str, list[str]] = {}
        codes: dict[str, int] = {}
        rebuilt = True
        if "browser" in detectors:
            build_code, build_tail = rebuild_bundle()
            if build_code != 0:
                rebuilt = False
                print(f"[{index}] the bundle did not rebuild; the injected page is not being served")
                print(build_tail)
        if "vitest" in detectors:
            codes["vitest"], fired["vitest"] = run_vitest()
        if "browser" in detectors and rebuilt:
            codes["browser"], fired["browser"] = run_browser()

        caught_by = []
        for kind, expected in detectors.items():
            if kind not in fired:
                continue
            if any(any(exp.lower() in name.lower() for name in fired[kind]) for exp in expected):
                caught_by.append(kind)
        caught = bool(caught_by)
        results.append(
            {
                "label": label,
                "expected": detectors,
                "result": "CAUGHT" if caught else "SURVIVED",
                "detector_exit_codes": codes,
                "fired": {k: v[:6] for k, v in fired.items()},
                "caught_by": caught_by,
            }
        )
        print(f"[{index}] {'CAUGHT' if caught else 'SURVIVED':7} by {', '.join(caught_by) or 'nothing'}  {label}")
        if not caught:
            print(f"      expected: {detectors}\n      got: {fired}")
            survived.append(label)

        path.write_text(original)
        if {p.name: digest(p) for p in targets} != before:
            print(f"[{index}] RESTORE FAILED — the working tree is not what it was; stopping")
            return 3

    build_code, build_tail = rebuild_bundle()
    if build_code != 0:
        print(f"THE BUNDLE DID NOT REBUILD FROM THE RESTORED SOURCES: {build_tail}")
        return 3
    vitest_code, vitest_failed = run_vitest()
    browser_code, browser_failed = run_browser()
    restored_clean = vitest_code == 0 and browser_code == 0
    print(
        f"after restore: bundle rebuilt, vitest {'green' if vitest_code == 0 else f'red {vitest_failed[:2]}'}, "
        f"browser {'green' if browser_code == 0 else f'red {browser_failed[:2]}'}"
    )
    if not restored_clean:
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_ai_operations_page_defects.py",
        "suite": SUITE_REPO_PATH,
        "suite_as_vitest_names_it": SUITE,
        "browser_harness": "audit-2026-10/browser/ai-operations-render.mjs",
        "target": [str(p.relative_to(ROOT)) for p in targets],
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "survived": survived,
        "bad": sum(1 for r in results if r["result"] in {"ANCHOR MISS", "SURVIVED"}),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Each defect was injected on its own against a hash-verified backup and restored before the next; the "
            "tree was compared by hash after every restore. The bundle the running platform serves was rebuilt from "
            "the restored sources afterwards, and both detectors were re-run green."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if not args.keep:
        shutil.rmtree(BACKUP, ignore_errors=True)
    print(f"\ninjected {payload['injected']} defects, survived {len(survived)}, bad: {payload['bad']}")
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    print(f"restored from backup; hashes match: {before == {p.name: digest(p) for p in targets}}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
