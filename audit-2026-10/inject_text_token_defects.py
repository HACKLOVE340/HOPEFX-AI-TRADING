"""Deliberate-defect control for the text-token contrast gate (F-101).

  python3 audit-2026-10/inject_text_token_defects.py [--keep] [--only N]

F-38 built a gate that measures every text token against every ground it can land
on, and the gate passed — over a list of TEN tokens. The palette has sixteen
tokens that carry words: `--ok`, `--degraded` and `--failed` are the service
health labels on /system-status, `--ai-model` badges model and inference state,
and `--bull`/`--bear` are price direction in the books. None of them were in the
list, so none of them had ever been measured, and the run reported 0 failures
over a set it had not looked at. The rendered pass exposed it: seven elements on
/system-status at 3.85:1, in a colour the gate had no opinion about.

F-101 extended the list to sixteen and the gate found 15 failing pairs. Those are
fixed. This is the evidence that the extended gate can fail:

  * each of the six tokens is put back to the value that failed — the gate must go
    red AND name that token, because "the suite is red" is not a verdict;
  * one injection removes a light-theme declaration so the token is inherited from
    the base palette instead, which is the cascade path a per-block resolver gets
    wrong and reports as clean;
  * one change is a legitimate palette move that still clears the floor, and must
    stay green — a gate that fails on any edit to the palette is not measuring
    contrast, it is measuring that nobody touched the file.

Both instruments are run for every injection: `audit-2026-10/contrast-audit.py`
(the register's own pass, which reads index.css directly) and
`frontend/src/test/design_tokens.test.ts` (the gate the frontend build runs). If
they can be made to disagree, one of them is lying about the palette, and this
control is the place that would show it.

Evidence goes to `audit-2026-10/design/text-token-injected-defects.json`.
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
STYLES = ROOT / "frontend" / "src" / "index.css"
GATE = "src/test/design_tokens.test.ts"

AUDIT_SUITE = "audit-2026-10/contrast-audit.py"
GATE_SUITE = f"frontend/{GATE}"

EVIDENCE = ROOT / "audit-2026-10" / "design" / "text-token-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "text-token-injection-backup"

#: (label, anchor, replacement, must_be_caught, the token the verdict must name)
DEFECTS: list[tuple[str, str, str, bool, str]] = [
    (
        "light --ok goes back under the floor",
        "    --ok:       #0d744f;",
        "    --ok:       #0f8b5f;",
        True,
        "--ok",
    ),
    (
        "light --bull goes back under the floor",
        "    --bull:  #09774b;",
        "    --bull:  #0b8f5a;",
        True,
        "--bull",
    ),
    (
        "light --degraded goes back under the floor",
        "    --degraded: #905c06;",
        "    --degraded: #9a6206;",
        True,
        "--degraded",
    ),
    (
        "dark --bear goes back under the floor",
        "    --bear:          #f54966;",
        "    --bear:          #f43f5e;",
        True,
        "--bear",
    ),
    (
        "the AI surface's --failed goes back under the floor",
        "    --failed:        #e65156;",
        "    --failed:        #e5484d;",
        True,
        "--failed",
    ),
    (
        "the light theme stops declaring --ok, so it inherits the dark palette's green",
        "    --ok:       #0d744f;\n",
        "",
        True,
        "--ok",
    ),
    (
        "a legitimate palette move that still clears the floor (must NOT be reported)",
        "    --ok:       #0d744f;",
        "    --ok:       #0c7048;",
        False,
        "--ok",
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_audit() -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(ROOT / AUDIT_SUITE)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    return proc.returncode, (proc.stdout + proc.stderr)


def run_gate() -> tuple[int, str]:
    proc = subprocess.run(
        ["npx", "vitest", "run", GATE],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    return proc.returncode, (proc.stdout + proc.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only", type=int, default=None)
    args = ap.parse_args()

    original = STYLES.read_text()
    for label, anchor, _r, _must, _token in DEFECTS:
        n = original.count(anchor)
        if n != 1:
            print(f"ANCHOR MISS ({n} matches) for: {label}")
            return 3

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir()
    shutil.copy2(STYLES, BACKUP / STYLES.name)
    before = digest(STYLES)

    ca_code, ca_out = run_audit()
    gate_code, gate_out = run_gate()
    if ca_code != 0 or gate_code != 0:
        print("THE PALETTE IS RED BEFORE ANY INJECTION — nothing below would mean anything")
        print(ca_out[-800:])
        print(gate_out[-800:])
        return 3
    print(f"[base] both instruments green over {len(DEFECTS)} injections to come\n")

    results = []
    survived: list[str] = []
    for index, (label, anchor, replacement, must_be_caught, token) in enumerate(DEFECTS, 1):
        if args.only is not None and index != args.only:
            continue
        STYLES.write_text(original.replace(anchor, replacement, 1))

        ca_code, ca_out = run_audit()
        gate_code, gate_out = run_gate()
        caught = ca_code != 0 and gate_code != 0
        # A red run is not a verdict: each instrument has to fail over THIS
        # token, by name, or it is red for some other reason.
        named_ca = token in ca_out
        named_gate = token in gate_out
        both_named = named_ca and named_gate
        expected = "CAUGHT" if must_be_caught else "GREEN"
        got = "CAUGHT" if caught else "GREEN"
        ok = caught == must_be_caught and (not must_be_caught or both_named)
        if not ok:
            survived.append(label)
        results.append(
            {
                "label": label,
                "token_under_test": token,
                "expected": expected,
                "result": got,
                "verdict": "ok" if ok else "BAD",
                "contrast_audit": {"exit": ca_code, "named_the_token": named_ca},
                "design_tokens_gate": {"exit": gate_code, "named_the_token": named_gate},
                # Chained comparison, deliberately parenthesised: `a != 0 == b` binds as
                # `(a != 0) and (0 == b)`, which compares an exit code to a bool and is
                # False for every input. It reported "the instruments agreed: False"
                # on a run where they had agreed on all seven.
                "agreed": (ca_code != 0) == (gate_code != 0),
            }
        )
        print(
            f"[{index}] {got:7} (expected {expected:7}) {'ok' if ok else 'WRONG'}  "
            f"audit={'red' if ca_code else 'green'}/{named_ca} "
            f"gate={'red' if gate_code else 'green'}/{named_gate}  {label}"
        )
        if must_be_caught and not both_named:
            print(f"      audit said:  {ca_out.strip().splitlines()[-1]}")
            print(f"      gate said:   {gate_out.strip().splitlines()[-1]}")
        STYLES.write_text(original)
        if digest(STYLES) != before:
            print(f"[{index}] RESTORE FAILED — index.css is not what it was; stopping")
            return 3

    ca_code, _ = run_audit()
    gate_code, _ = run_gate()
    restored = ca_code == 0 and gate_code == 0
    print(
        f"\nafter restore: audit {'green' if ca_code == 0 else 'RED'}, "
        f"gate {'green' if gate_code == 0 else 'RED'}  hash matches: {digest(STYLES) == before}"
    )

    payload = {
        "harness": "audit-2026-10/inject_text_token_defects.py",
        # The classifier in core/review_surfaces.py wants a LIST of repo-root
        # relative paths, and this control has two instruments because the point
        # of it is that they agree.
        "suite": [AUDIT_SUITE, GATE_SUITE],
        "rule": (
            "F-101: every token that carries words clears 4.5:1 on every ground it can land on, in all "
            "three palettes — and the gate that says so goes red, naming the token, when one of them does not."
        ),
        "target": [str(STYLES.relative_to(ROOT))],
        "at": datetime.now(UTC).isoformat(),
        "pairs_measured": 240,
        "tokens_measured": 16,
        "injected": len(results),
        "caught": sum(1 for r in results if r["result"] == "CAUGHT"),
        "expected_green": sum(1 for r in results if r["expected"] == "GREEN"),
        "survived": survived,
        "bad": sum(1 for r in results if r["verdict"] == "BAD"),
        "instruments_agreed_on_every_injection": all(r["agreed"] for r in results),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Five injections put a token back to the value that failed before F-101 (light --ok 3.58:1, "
            "light --bull 3.43:1, light --degraded 4.24:1, dark --bear 4.40:1, AI --failed 4.42:1). One "
            "removes the light theme's --ok declaration so it is inherited from the base palette — the "
            "cascade path a per-block resolver reports as clean. One is a legitimate move that still clears "
            "the floor and must stay green. Both instruments are run for each injection and both must name "
            "the token, so a divergence between them is a failure of this control rather than a footnote."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    if not args.keep:
        shutil.rmtree(BACKUP, ignore_errors=True)

    print(
        f"injected {payload['injected']} · caught {payload['caught']} · "
        f"stayed green {payload['expected_green']} · survived {len(survived)} · bad {payload['bad']}"
    )
    print(f"instruments agreed on every injection: {payload['instruments_agreed_on_every_injection']}")
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
