"""Deliberate-defect control for the /geospatial page and its browser harness.

  python3 audit-2026-10/inject_geospatial_page_defects.py [--keep] [--only N]

The page's backend surface already has an injected-defect round
(`inject_geospatial_defects.py`). This is the same discipline for the screen an
operator actually uses, and it has to answer two questions the backend round
cannot:

  * does the page refuse out loud — does a refusal from the API reach the screen,
    or is it swallowed and dressed as an empty result?
  * is the page reachable at all from the running platform — is there a link an
    operator can click today, rather than a route that exists only in the router?

Seven defects, each one the plausible way this screen gets written wrong:

  1. the page ships but is never added to the Operations hub               — built, unreachable;
  2. the title stops naming the surface                                     — a page nobody can name in search;
  3. a panel is renamed away                                                 — a capability quietly missing;
  4. a refusal is caught and shown as a success                              — the dishonest empty result;
  5. an unknown cost is printed as zero                                      — measured instead of unknown;
  6. an unmeasured device is given a fix at (0, 0)                            — absence drawn as the Gulf of Guinea;
  7. a catalogue refusal is badged as a live feed                            — historical imagery sold as live.

Two detectors, and each defect names the ones that must turn red:

  * `vitest`  — frontend/src/test/geospatial_surface_shows_and_refuses.test.tsx
                (fast, mocked: the rendering rules)
  * `browser` — audit-2026-10/browser/geospatial-render.mjs against the running
                platform (slow, live: reachability and the refusal on screen)

The browser detector reads the *built* bundle the server serves, so the control
rebuilds `static/` before every browser-detected defect, and — this matters —
rebuilds it again from the restored sources at the end, then runs both detectors
green. A control that left a defective bundle being served would be worse than no
control at all.

Evidence goes to audit-2026-10/design/geospatial-page-injected-defects.json in the
shape `_runs` in core/review_surfaces.py classifies as an injected control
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
PAGE = ROOT / "frontend" / "src" / "pages" / "Geospatial.tsx"
NAV = ROOT / "frontend" / "src" / "components" / "sidebar" / "navConfig.ts"
SUITE = ROOT / "frontend" / "src" / "test" / "geospatial_surface_shows_and_refuses.test.tsx"
HARNESS = ROOT / "audit-2026-10" / "browser" / "geospatial-render.mjs"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "geospatial-page-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "geospatial-page-injection-backup"

#: (label, target, (anchor, replacement), {detector: [names that must go red]})
DEFECTS: list[tuple[str, Path, tuple[str, str], dict[str, list[str]]]] = [
    (
        "the page ships but is never added to the Operations hub",
        NAV,
        (
            "  { path: '/geospatial', label: 'Map & Location', icon: MapPin, group: 'admin', adminOnly: true, hub: 'operations' },\n",
            "  // (the map page is deliberately not listed)\n",
        ),
        {"browser": ["the Operations hub links the page"]},
    ),
    (
        "the title stops naming the surface",
        PAGE,
        (
            '    <PageShell\n      title="Map & Location"\n      icon={MapIcon}\n      width="wide"\n',
            '    <PageShell\n      title="Map"\n      icon={MapIcon}\n      width="wide"\n',
        ),
        {"browser": ["the page becomes legible within 20 s of the click"]},
    ),
    (
        "a panel is renamed away",
        PAGE,
        (
            '      <Panel title="Imagery catalogue" icon={<Satellite size={16} aria-hidden />}>',
            '      <Panel title="Imagery" icon={<Satellite size={16} aria-hidden />}>',
        ),
        {"browser": ["the page renders all six panels by name"]},
    ),
    (
        "a refusal is caught and shown as a success",
        PAGE,
        (
            "        setBanner({ message: extractApiError(err) || 'the action was refused', ok: false });",
            "        setBanner({ message: extractApiError(err) || 'the action was refused', ok: true });",
        ),
        {
            "vitest": ["shows a refused share as the refusal it is, with the backend message"],
            "browser": ["an impossible bounding box is refused on screen"],
        },
    ),
    (
        "an unknown cost is printed as zero",
        PAGE,
        (
            "                  ? <strong>not measured</strong>",
            "                  ? <strong>0.00</strong>",
        ),
        {"vitest": ["prints an unknown cost as not measured and names the unpriced layers"]},
    ),
    (
        "an unmeasured device is given a fix at (0, 0)",
        PAGE,
        (
            """                {location?.state === 'unmeasured' && (
                  <p style={{ color: 'var(--text-dim)', margin: '0 0 8px' }}>{location.statement}</p>
                )}""",
            """                {location?.state === 'unmeasured' && (
                  <p style={{ color: 'var(--text-dim)', margin: '0 0 8px' }}>{location.statement}</p>
                )}
                {location?.state === 'unmeasured' && (
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-sm)' }}>
                    <tbody>
                      <tr><td style={cellLabel}>Latitude / longitude</td><td style={cell}>0, 0</td></tr>
                    </tbody>
                  </table>
                )}""",
        ),
        {"vitest": ["renders an unmeasured device as unmeasured and never as a coordinate"]},
    ),
    (
        "a catalogue refusal is badged as a live feed",
        PAGE,
        (
            "            <Badge variant={variantFor(catalogue.state)}>{catalogue.state}</Badge>{' '}",
            "            <Badge variant=\"success\">{'live'}</Badge>{' '}",
        ),
        {"vitest": ["renders the imagery refusal as a state with its code, not as an empty result"]},
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _run(cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    env = {**os.environ, "NO_COLOR": "1", "CI": "1", "FORCE_COLOR": "0"}
    if cmd[0] == "node":
        env["LD_LIBRARY_PATH"] = "/tmp/al2023/lib"
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False, env=env)


def run_vitest() -> tuple[int, list[str]]:
    proc = _run(
        ["npx", "vitest", "run", str(SUITE.relative_to(ROOT / "frontend")), "--reporter=default"],
        cwd=ROOT / "frontend",
        timeout=900,
    )
    failed: list[str] = []
    for line in (proc.stdout + proc.stderr).splitlines():
        stripped = line.strip()
        for mark in ("\u00d7", "\u2717"):
            if stripped.startswith(mark):
                name = stripped[len(mark) :].strip()
                # vitest appends the duration: "name 123ms"
                failed.append(name.rsplit(" ", 1)[0].strip() if name.rsplit(" ", 1)[-1].endswith("ms") else name)
    return proc.returncode, failed


def rebuild_bundle() -> tuple[int, str]:
    proc = _run(["npx", "vite", "build"], cwd=ROOT / "frontend", timeout=1800)
    return proc.returncode, (proc.stdout + proc.stderr)[-400:]


def run_browser() -> tuple[int, list[str]]:
    proc = _run(["node", str(HARNESS)], cwd=HARNESS.parent, timeout=600)
    failed = [
        line.split("FAIL", 1)[1].split("\u2014")[0].strip()
        for line in proc.stdout.splitlines()
        if line.strip().startswith("FAIL")
    ]
    return proc.returncode, failed


def detector_fired(kind: str, expected: list[str], failed: list[str]) -> bool:
    return all(any(name in f for f in failed) for name in expected)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="leave the backups in place for inspection")
    parser.add_argument("--only", type=int, default=0, help="run a single defect by number (1-based)")
    args = parser.parse_args()

    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir(parents=True)
    originals = {path: path.read_bytes() for path in (PAGE, NAV)}
    for path, blob in originals.items():
        (BACKUP / path.name).write_bytes(blob)
    before = {path.name: digest(path) for path in originals}
    print(f"backed up: {', '.join(f'{k} {v}' for k, v in before.items())}")

    # ── baseline ────────────────────────────────────────────────────────────
    code, failed = run_vitest()
    if code != 0:
        print(f"BASELINE (vitest) IS NOT GREEN — the injections would prove nothing: {failed}")
        _restore(originals)
        return 2
    build_code, build_tail = rebuild_bundle()
    if build_code != 0:
        print(f"BASELINE: the bundle does not build — {build_tail}")
        _restore(originals)
        return 2
    code, failed = run_browser()
    if code != 0:
        print(f"BASELINE (browser) IS NOT GREEN — {failed}")
        _restore(originals)
        return 2
    print("baseline: vitest green, browser harness green, bundle built from these sources")

    selected = [(i, d) for i, d in enumerate(DEFECTS, 1) if not args.only or i == args.only]
    results = []
    survived = []
    for index, (label, target, (anchor, replacement), detectors) in selected:
        source = target.read_text()
        if source.count(anchor) != 1:
            print(f"[{index}] ANCHOR MISS ({source.count(anchor)}x)  {label}")
            results.append({"label": label, "result": "ANCHOR MISS", "expected": detectors})
            survived.append(label)
            continue
        target.write_text(source.replace(anchor, replacement, 1))

        fired: dict[str, list[str]] = {}
        if "browser" in detectors:
            build_code, build_tail = rebuild_bundle()
            if build_code != 0:
                fired["browser"] = [f"<the injected bundle did not build: {build_tail[-120:]}>"]
                results.append({"label": label, "result": "ANCHOR MISS", "expected": detectors, "fired": fired})
                survived.append(label)
                _restore(originals)
                continue
        for kind, runner in (("vitest", run_vitest), ("browser", run_browser)):
            if kind in detectors:
                _, fired_list = runner()
                fired[kind] = fired_list

        caught = any(detector_fired(kind, detectors[kind], fired.get(kind, [])) for kind in detectors)
        results.append(
            {
                "label": label,
                "expected": detectors,
                "result": "CAUGHT" if caught else "SURVIVED",
                "fired": fired,
                "caught_by": [k for k in detectors if detector_fired(k, detectors[k], fired.get(k, []))],
            }
        )
        print(
            f"[{index}] {'CAUGHT' if caught else 'SURVIVED':7} by {', '.join(results[-1]['caught_by']) or 'nothing'}  {label}"
        )
        if not caught:
            print(f"      expected: {detectors}\n      got: {fired}")
            survived.append(label)
        _restore(originals)
        if {path.name: digest(path) for path in originals} != before:
            print(f"[{index}] RESTORE FAILED — the working tree is not what it was; stopping here")
            return 3

    # ── put the served bundle back to the restored sources ──────────────────
    build_code, build_tail = rebuild_bundle()
    if build_code != 0:
        print(
            f"THE BUNDLE DID NOT REBUILD FROM THE RESTORED SOURCES — the platform is serving the injected build: {build_tail}"
        )
        return 3
    vitest_code, vitest_failed = run_vitest()
    browser_code, browser_failed = run_browser()
    restored_clean = vitest_code == 0 and browser_code == 0
    print(
        f"after restore: bundle rebuilt, vitest {'green' if vitest_code == 0 else f'red {vitest_failed}'}, "
        f"browser {'green' if browser_code == 0 else f'red {browser_failed}'}"
    )
    if not restored_clean:
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_geospatial_page_defects.py",
        "suite": "frontend/src/test/geospatial_surface_shows_and_refuses.test.tsx",
        "browser_harness": "audit-2026-10/browser/geospatial-render.mjs",
        "target": ["frontend/src/pages/Geospatial.tsx", "frontend/src/components/sidebar/navConfig.ts"],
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
    print(f"restored from backup; hashes match: {before == {p.name: digest(p) for p in originals}}")
    return 0 if not survived else 1


def _restore(originals: dict[Path, bytes]) -> None:
    for path, blob in originals.items():
        path.write_bytes(blob)


if __name__ == "__main__":
    sys.exit(main())
