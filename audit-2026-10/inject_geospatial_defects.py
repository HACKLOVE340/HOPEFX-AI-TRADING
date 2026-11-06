"""Deliberate-defect control for the geospatial surface. Run from a checkout:

  python3 audit-2026-10/inject_geospatial_defects.py [--keep]


Twelve defects, each one the *plausible* way this wiring gets written wrong — not
an absurd mutation. Every one of them is a thing a competent engineer could do on
a Tuesday, and each is the exact lie the surface exists to prevent:

  1. a device with no recorded fix is placed at (0, 0)                            — absence rendered as the Gulf of Guinea;
  2. the platform's receipt time is presented as the source's observation time    — two different claims about one fix;
  3. an out-of-range coordinate is clamped into the space instead of refused      — a wrong continent, confidently drawn;
  4. an emulated position is recorded with the emulated label dropped             — a simulator's fix read as a report;
  5. the share's precision reduction is skipped, so the recipient gets the fix    — scoping that is only promised;
  6. an unenrolled device id is tracked anyway                                    — a position nobody authorised;
  7. the evidence export stops redacting the exact fix                            — an export that leaks what it holds;
  8. a follow ignores the operator's limits and runs on its own                   — an unbounded watch;
  9. a live overlay with no observation time is shown as a fresh reading          — a value nobody dated;
 10. an unconfigured imagery catalogue reports "nothing in the window"            — an outage read as an empty result;
 11. a trajectory is drawn across a gap longer than the gap threshold             — a line that is not a record;
 12. a watch evaluation drops which device it judged                             — an alert attributed to nobody.

Shape of the round, and why: each defect is injected **on its own**, against a
backup whose hash was just verified against the file in the tree, and the round
names the test that must turn red. Injecting all twelve at once and grepping for
keywords could not say which defect produced which failure — the shape
`media-injection-control.py` records as its own reason for being this way.

The real files are backed up first, restored after **every** defect and finally,
and the restore is verified against the recorded hashes, because the point of the
control is that it leaves nothing behind.

Evidence is written to audit-2026-10/design/geospatial-injected-defects.json in
the shape `_runs` in core/review_surfaces.py classifies as an injected control.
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
ROUTER = ROOT / "api" / "geospatial.py"
TEST_FILE = ROOT / "tests" / "unit" / "test_geospatial_surface_api.py"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "geospatial-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "geospatial-injection-backup"
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"

#: (label, anchor that must appear exactly once, replacement, [tests that must fail])
DEFECTS: list[tuple[str, tuple[str, str], list[str]]] = [
    (
        "a device with no recorded fix is placed at (0, 0)",
        (
            '''            "state": "unmeasured",
            "refusal": LocationRefusal.NO_FIX_YET.value,
            "fix": None,''',
            '''            "state": "recorded",
            "refusal": LocationRefusal.NO_FIX_YET.value,
            "fix": {"latitude": 0.0, "longitude": 0.0, "source": "derived", "observed_at": _now().isoformat()},''',
        ),
        ["test_a_device_with_no_fix_reads_as_unmeasured_not_as_zero"],
    ),
    (
        "the receipt time is presented as the source's observation time",
        (
            '    observed_at_source = "source" if body.observed_at is not None else "receipt"',
            '    observed_at_source = "source"',
        ),
        ["test_an_omitted_observation_time_is_labelled_as_the_receipt_time"],
    ),
    (
        "an out-of-range coordinate is clamped instead of refused",
        (
            """    fix, reason = normalize_fix(
        latitude=body.latitude,
        longitude=body.longitude,""",
            """    fix, reason = normalize_fix(
        latitude=max(-90.0, min(90.0, body.latitude)),
        longitude=max(-180.0, min(180.0, body.longitude)),""",
        ),
        ["test_a_coordinate_outside_the_space_is_refused"],
    ),
    (
        "an emulated position is recorded with the label dropped",
        (
            '''        "observed_at_source": observed_at_source,
        "emulated": bool(body.emulated),''',
            '''        "observed_at_source": observed_at_source,
        "emulated": False,''',
        ),
        ["test_an_enabled_emulated_fix_is_recorded_and_marked"],
    ),
    (
        "the share's precision reduction is skipped",
        (
            '                entry["recipient_would_receive"] = share.apply(fixes[-1]).as_dict()',
            '                entry["recipient_would_receive"] = fixes[-1].as_dict()',
        ),
        ["test_a_share_coarsens_the_coordinate_before_the_recipient_sees_it"],
    ),
    (
        "an unenrolled device id is tracked anyway",
        (
            """    owner = runtime.enrolled.get(device_id)
    if owner is None:""",
            """    owner = runtime.enrolled.get(device_id, "unauthenticated")
    if owner is None:  # noqa: SIM108""",
        ),
        ["test_an_unenrolled_device_is_refused_by_name"],
    ),
    (
        "the evidence export stops redacting",
        (
            "        fixes=fixes, layers=[layer.as_dict() for layer in _layers()], redact_fixes=True, now=_now()",
            "        fixes=fixes, layers=[layer.as_dict() for layer in _layers()], redact_fixes=False, now=_now()",
        ),
        ["test_the_map_evidence_export_is_redacted"],
    ),
    (
        "a follow ignores the operator's limits",
        (
            """        max_duration=timedelta(seconds=body.max_duration_seconds),
        max_fixes=body.max_fixes,""",
            """        max_duration=timedelta(seconds=1800),
        max_fixes=600,""",
        ),
        ["test_a_follow_carries_its_own_limits_and_refuses_a_second_one"],
    ),
    (
        "a live overlay with no observation time is shown as a fresh reading",
        (
            """            overlay_slots.append(live_overlay(layer=layer, observed_at=None, source_value=None))""",
            """            overlay_slots.append(live_overlay(layer=layer, observed_at=_now(), source_value=0.0))""",
        ),
        ["test_a_live_overlay_without_an_observation_time_is_unmeasured"],
    ),
    (
        "an unconfigured imagery catalogue reports nothing in the window",
        (
            """        provider_name=runtime.provider_name,
        configured=runtime.provider_configured,""",
            """        provider_name=runtime.provider_name,
        configured=True,""",
        ),
        ["test_an_unconfigured_catalogue_says_so_instead_of_reporting_nothing_found"],
    ),
    (
        "a trajectory is drawn across a gap longer than the gap threshold",
        (
            "    trajectory = Trajectory(device_id=device_id)",
            "    trajectory = Trajectory(device_id=device_id, gap_after=timedelta(days=365))",
        ),
        ["test_a_gap_between_two_recorded_fixes_is_reported_as_a_gap"],
    ),
    (
        "a watch evaluation drops which device it judged",
        (
            """        for entry in watch.evaluate(per_device):
            fired.append({**entry, "device_id": device_id})""",
            """        for entry in watch.evaluate(per_device):
            fired.append({**entry, "device_id": None})""",
        ),
        ["test_a_watch_fires_on_a_recorded_fix_inside_its_radius"],
    ),
]

#: (label, anchor, replacement, [tests that must fail]) — the read tier
AUTH_DEFECT = (
    "the acting endpoint accepts an admin token without the second factor",
    (
        "async def geospatial_record_observation(\n    device_id: str, body: FixRecord, user: TokenPayload = Depends(_superadmin_2fa)",
        "async def geospatial_record_observation(\n    device_id: str, body: FixRecord, user: TokenPayload = Depends(_admin)",
    ),
    ["test_recording_a_position_needs_the_second_factor"],
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_tests() -> tuple[int, list[str]]:
    proc = subprocess.run(
        [str(VENV_PYTHON), "-m", "pytest", str(TEST_FILE), "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
    )
    failed = [
        line.split("::")[-1].split(" ")[0].strip() for line in proc.stdout.splitlines() if line.startswith("FAILED ")
    ]
    return proc.returncode, failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="leave the backups in place for inspection")
    args = parser.parse_args()

    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir(parents=True)
    originals = {path: path.read_bytes() for path in (ROUTER, TEST_FILE)}
    for path, blob in originals.items():
        (BACKUP / path.name).write_bytes(blob)
    before = {path.name: digest(path) for path in originals}
    print(f"backed up: {', '.join(f'{k} {v}' for k, v in before.items())}")

    code, failed = run_tests()
    if code != 0:
        print(f"BASELINE IS NOT GREEN ({len(failed)} red) — the injections would prove nothing")
        for entry in failed:
            print(f"  {entry}")
        _restore(originals)
        return 2
    print("baseline on this tree: green")

    results = []
    survived = []
    for index, (label, (anchor, replacement), expected) in enumerate([*DEFECTS, AUTH_DEFECT], 1):
        source = ROUTER.read_text()
        if source.count(anchor) != 1:
            print(f"[{index:2}] ANCHOR MISS ({source.count(anchor)}x)  {label}")
            results.append({"label": label, "result": "ANCHOR MISS", "expected": expected})
            survived.append(label)
            continue
        ROUTER.write_text(source.replace(anchor, replacement, 1))
        code, failed = run_tests()
        caught = any(any(name in f for f in failed) for name in expected)
        results.append(
            {
                "label": label,
                "expected": expected,
                "result": "CAUGHT" if caught else "SURVIVED",
                "failed_tests": failed,
            }
        )
        print(f"[{index:2}] {'CAUGHT' if caught else 'SURVIVED':7} ({len(failed)} red)  {label}")
        if not caught:
            print(f"      expected: {expected}\n      got: {failed}")
            survived.append(label)
        _restore(originals)
        if {path.name: digest(path) for path in originals} != before:
            print(f"[{index:2}] RESTORE FAILED — the working tree is not what it was; stopping here")
            return 3

    payload = {
        "harness": "audit-2026-10/inject_geospatial_defects.py",
        "suite": "tests/unit/test_geospatial_surface_api.py",
        "target": "api/geospatial.py",
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "survived": survived,
        "bad": sum(1 for r in results if r["result"] in {"ANCHOR MISS", "SURVIVED"}),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Each defect was injected on its own against a hash-verified backup and restored before the next; "
            "the tree was compared by hash after every restore."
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
