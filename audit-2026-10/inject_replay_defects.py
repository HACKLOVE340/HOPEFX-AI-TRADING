"""Deliberate-defect control for the replay transport and the practice ticket.

  python3 audit-2026-10/inject_replay_defects.py [--keep] [--only N]

`POST /play`, `/pause`, `/resume`, `/stop`, `/speed` and `/orders` had no caller
on any screen (`audit-2026-10/source/write-route-reachability.json`). They do now
— `frontend/src/pages/ReplayPage.tsx` — and this is the round that asks whether
the new controls can fail.

Eight defects, each one the plausible way this surface gets written wrong:

  1. Play is offered while the session is already playing        — a control that does nothing;
  2. Stop stays enabled on a session that is already finished    — the same, at the other end;
  3. a refused transport call is swallowed into `console.error`  — a refusal that looks like a working button;
  4. the practice ticket submits with no size                    — an order nobody asked for;
  5. the ticket stops saying it is a practice order              — simulated fills read as real ones;
  6. a recorded stop is shown without "not enforced"             — a position that looks protected;
  7. `stop_loss` / `take_profit` are accepted and dropped again  — the original defect, in the engine;
  8. a MARKET order silently ignores a price it was given        — the original defect, in the router.

Two detectors, and each defect names the check that must turn red:

  * `vitest`  — frontend/src/test/replay_transport_and_practice_orders.test.tsx
  * `pytest`  — tests/unit/test_replay_transport_controls.py

Both are re-run green after the sources are restored and the hashes compared; a
control that left a defective file behind would be worse than no control at all.

Evidence goes to `audit-2026-10/design/replay-transport-injected-defects.json`,
in the shape `core/review_surfaces.py` classifies as an injected control.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
PAGE = FRONTEND / "src" / "pages" / "ReplayPage.tsx"
ENGINE = ROOT / "replay" / "engine.py"
ROUTER = ROOT / "replay" / "router.py"
PAGE_SUITE = "src/test/replay_transport_and_practice_orders.test.tsx"
PAGE_SUITE_REPO_PATH = f"frontend/{PAGE_SUITE}"
API_SUITE = "tests/unit/test_replay_transport_controls.py"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "replay-transport-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "replay-injection-backup"

#: (label, target, anchor, replacement, detectors — each with the test that must fail)
DEFECTS: list[tuple[str, Path, str, str, dict[str, list[str]]]] = [
    (
        "Play is offered while the session is already playing",
        PAGE,
        "                  disabled={transportMut.isPending || selected.status === 'playing' || selected.status === 'finished'}\n"
        "                  title={selected.status === 'playing' ? 'The session is already playing'",
        "                  disabled={transportMut.isPending}\n"
        "                  title={selected.status === 'playing' ? 'The session is already playing'",
        {"vitest": ["offers pause and stop while the engine is playing"]},
    ),
    (
        "Stop stays enabled on a session that is already finished",
        PAGE,
        "                  disabled={transportMut.isPending || selected.status === 'idle' || selected.status === 'finished'}\n"
        '                  title="Stop and finish the session',
        '                  disabled={transportMut.isPending}\n                  title="Stop and finish the session',
        {"vitest": ["will not restart, pause or step a finished session"]},
    ),
    (
        "a refused transport call is swallowed",
        PAGE,
        "    onError: (err: unknown) =>\n"
        "      setBanner({ message: extractApiError(err, 'the transport call was refused'), ok: false }),",
        "    onError: () => undefined,",
        {"vitest": ["shows a refused transport call instead of swallowing it"]},
    ),
    (
        "the practice ticket submits with no size",
        PAGE,
        "                    disabled={orderMut.isPending || !(Number(orderSize) > 0)\n"
        "                      || (orderType === 'LIMIT' && !(Number(orderPrice) > 0))\n"
        "                      || selected.status === 'finished'}\n",
        "                    disabled={orderMut.isPending || selected.status === 'finished'}\n",
        {"vitest": ["will not submit without a size, or a LIMIT order without a price"]},
    ),
    (
        "the ticket stops saying it is a practice order",
        PAGE,
        "                  Nothing here reaches a broker or an exchange.",
        "                  Fills are simulated.",
        {"vitest": ["says it is a practice order and what is not enforced"]},
    ),
    (
        "a recorded stop is shown without the not-enforced label",
        PAGE,
        "                      <> · <span style={{ color: 'var(--warning, var(--loss))' }}>stops recorded, not enforced</span></>",
        "                      <> · <span>stops applied</span></>",
        {"vitest": ["records a stop, sends it, and reports it as recorded rather than protective"]},
    ),
    (
        "stop_loss and take_profit are accepted and dropped again",
        ENGINE,
        '            "stop_loss": stop_loss,',
        '            "stop_loss": None,',
        {"pytest": ["test_a_stop_is_recorded_and_reported_as_not_enforced"]},
    ),
    (
        "a MARKET order silently ignores the price it was given",
        ROUTER,
        '        if order_type == "MARKET" and req.price is not None:\n'
        "            raise HTTPException(\n"
        "                status_code=400,\n"
        "                detail=(\n"
        '                    "A MARKET practice order fills at the replay bar\'s close; drop the price, or send "\n'
        '                    "order_type=LIMIT to have it filled at yours."\n'
        "                ),\n"
        "            )\n",
        "",
        {"pytest": ["test_a_market_order_fills_at_the_bar_and_refuses_a_price_it_cannot_honour"]},
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_page_suite() -> tuple[int, list[str]]:
    """Run the page suite; the names come from vitest's JSON report.

    The text reporter only draws its `×` markers on a terminal, so scraping
    stdout in a captured subprocess would find no failures at all and report a
    caught defect as SURVIVED.
    """
    report = Path(tempfile.gettempdir()) / "replay-injection-vitest.json"
    report.unlink(missing_ok=True)
    proc = subprocess.run(
        ["npx", "vitest", "run", PAGE_SUITE, "--reporter=json", f"--outputFile={report}"],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    failed: list[str] = []
    if report.exists():
        try:
            payload = json.loads(report.read_text())
            for file_result in payload.get("testResults", []):
                for assertion in file_result.get("assertionResults", []):
                    if assertion.get("status") == "failed":
                        failed.append(assertion.get("fullName") or assertion.get("title") or "<unnamed>")
            if not payload.get("testResults"):
                # A transform error, a missing file, a mis-scoped reporter: the
                # suite did not run, so nothing was detected. Say that rather
                # than letting the exit code stand in for a failing assertion.
                reason = str(payload.get("error") or payload.get("message") or "no test results in the report")
                failed = ["<the suite did not run> " + reason.splitlines()[0][:160]]
        except (json.JSONDecodeError, AttributeError) as exc:
            failed = [f"<unreadable report> {exc}"]
    if not failed and proc.returncode != 0:
        tail = (proc.stdout + proc.stderr).strip().splitlines()
        failed = ["<no assertion report> " + (tail[-1].strip() if tail else "no output")]
    return proc.returncode, failed


def run_api_suite() -> tuple[int, list[str]]:
    proc = subprocess.run(
        [
            str(ROOT / ".venv" / "bin" / "python"),
            "-m",
            "pytest",
            API_SUITE,
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
            "--tb=no",
            "-rf",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    output = proc.stdout + proc.stderr
    failed = [
        line.split("::")[-1].strip()
        for line in output.splitlines()
        if line.startswith("FAILED") or line.startswith("ERROR")
    ]
    if not failed and proc.returncode != 0:
        failed = ["<no pytest report> " + (output.strip().splitlines() or ["no output"])[-1]]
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

    page_code, page_failed = run_page_suite()
    api_code, api_failed = run_api_suite()
    if page_code != 0 or api_code != 0:
        print("A DETECTOR IS RED BEFORE ANY INJECTION — nothing below would mean anything")
        print(f"  page  {page_code}: {page_failed[:3]}")
        print(f"  api   {api_code}: {api_failed[:3]}")
        return 3
    print(f"[base] page suite green · api suite green ({len(DEFECTS)} injections to come)\n")

    results = []
    survived: list[str] = []
    for index, (label, path, anchor, replacement, detectors) in enumerate(DEFECTS, 1):
        if args.only is not None and index != args.only:
            continue
        original = path.read_text()
        path.write_text(original.replace(anchor, replacement))

        fired: dict[str, list[str]] = {}
        codes: dict[str, int] = {}
        if "vitest" in detectors:
            codes["vitest"], fired["vitest"] = run_page_suite()
        if "pytest" in detectors:
            codes["pytest"], fired["pytest"] = run_api_suite()

        caught_by = [
            kind
            for kind, expected in detectors.items()
            if kind in fired and any(any(exp.lower() in name.lower() for name in fired[kind]) for exp in expected)
        ]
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

    page_code, page_failed = run_page_suite()
    api_code, api_failed = run_api_suite()
    print(
        f"after restore: page suite {'green' if page_code == 0 else f'red {page_failed[:2]}'}, "
        f"api suite {'green' if api_code == 0 else f'red {api_failed[:2]}'}"
    )
    if page_code != 0 or api_code != 0:
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_replay_defects.py",
        # Both suites, as a list of repository-root-relative paths: an evidence
        # artifact is read by people and by the review-surface suite, which
        # resolves every path it names from the root — and reads a single string
        # with a comma in it as one path. `_harnesses` joins a list for display.
        "suite": [PAGE_SUITE_REPO_PATH, API_SUITE],
        "suite_as_vitest_names_it": PAGE_SUITE,
        "target": [str(p.relative_to(ROOT)) for p in targets],
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "survived": survived,
        "bad": sum(1 for r in results if r["result"] in {"ANCHOR MISS", "SURVIVED"}),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Each defect was injected on its own against a hash-verified backup and restored before the next; the "
            "tree was compared by hash after every restore, and both detectors were re-run green at the end."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if not args.keep:
        shutil.rmtree(BACKUP, ignore_errors=True)
    print(f"\ninjected {payload['injected']} defects, survived {len(survived)}, bad: {payload['bad']}")
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    print(f"hashes match: {before == {p.name: digest(p) for p in targets}}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
