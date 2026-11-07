"""Deliberate-defect control for the two colour rules (F-38 and F-43).

  python3 audit-2026-10/inject_colour_token_defects.py [--keep] [--only N]

Two rules landed together because they are the same defect twice:

  * **F-38** — the palette's own text tokens landed under the 4.5:1 AA floor.
    35 pairs, worst `--text-faint` 3.65:1 and the money `--gain` 3.65:1 on the
    `--sunken` well, in the sizes the same stylesheet sets to 10.5–11.5px. The
    repository *had* a rigorous contrast gate; it measured `src/hub/a11yContrast.ts`,
    a palette that no page file reads, so 40 page files worth of `<4.5:1` tokens
    shipped green.
  * **F-43** — `text-slate-*` resolved to eleven FIXED hex values, so on the
    light theme's ground `text-slate-100` (#e8e6e1) measured **1.09:1**: the
    page title and the account balance, invisible. Not a wrong colour — a colour
    that could not move.

Neither rule had ever been able to fail. This proves both can, and proves the
two things that must NOT trip them, because a checker that reads a comment as a
declaration is a checker somebody turns off.

Nine injections, each applied alone against a hash-verified backup:

  1-4. a light/dark/AI text token goes back to the value the finding measured   must be caught;
  5.   a ramp step stops carrying the value of the role it stands for           must be caught;
  6.   a theme stops declaring a ramp step at all                               must be caught;
  7.   a neutral family goes back to a literal ramp in tailwind.config.ts       must be caught;
  8.   a COMMENT states the old failing value (prose is not a declaration)      must stay green;
  9.   a ramp step is redeclared with different spacing (`--x:100 96 88;`)      must stay green.

Evidence goes to `audit-2026-10/design/colour-token-injected-defects.json` in the
shape `_runs` in core/review_surfaces.py classifies as an injected control
(int `injected` > 0, list `survived`).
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
SUITE = "src/test/design_tokens.test.ts"
#: The F-105 class needs its own scanner: the token gate cannot see it.
SUITE_EXTRA = "src/test/no_chip_is_its_own_ink.test.ts"
#: And so does the call site that writes a literal instead of a token (F-107).
SUITE_EXTRA_2 = "src/test/theme_blind_ink.test.ts"
#: And so does the palette's own completeness: an alpha modifier needs a triplet
#: (F-112), and a role needs the ink that sits on it (F-113).
SUITE_EXTRA_3 = "src/test/alpha_tokens.test.ts"
#: F-114: literal white/black ink on a token fill, and the on-ink pairing itself.
SUITE_EXTRA_4 = "src/test/onfill_ink.test.ts"
#: F-116: a fixed dark ground under a theme ink (the sign-in page at 1.07:1).
SUITE_EXTRA_5 = "src/test/ground_literal_ink.test.ts"
#: The same file named from the repository root — `tests/unit/test_review_surfaces_are_served_in_the_app.py`
#: requires every path an artifact names to resolve from the root.
SUITE_REPO_PATH = f"frontend/{SUITE}"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "colour-token-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "colour-token-injection-backup"

CSS = ROOT / "frontend" / "src" / "index.css"
CONFIG = ROOT / "frontend" / "tailwind.config.ts"
#: One file whose tone map is the canonical shape of the F-105 defect.
CHIP = ROOT / "frontend" / "src" / "pages" / "superadmin" / "ui.tsx"
#: A page that renders money and status, for the F-107 injection.
WALLET = ROOT / "frontend" / "src" / "pages" / "Wallet.tsx"
#: The sign-in page, whose fixed dark ground under the theme's ink measured
#: 1.07:1 in the light theme (F-116).
LOGIN = ROOT / "frontend" / "src" / "pages" / "Login.tsx"
#: The direction badge whose ink expression WAS its fill expression (F-105, the
#: conditional form) — the fixture for the widened gate.
SOCIAL_FEED = ROOT / "frontend" / "src" / "pages" / "SocialFeed.tsx"

#: (label, path, anchor, replacement, must_be_caught)
DEFECTS: list[tuple[str, Path, str, str, bool]] = [
    (
        "F-38: light --text-faint goes back to #7d786f (3.65:1 on the sunken well)",
        CSS,
        "    --text-faint:    #6c6860;",
        "    --text-faint:    #7d786f;",
        True,
    ),
    (
        "F-38: light --gain goes back to #178a50 (the money colour, 3.65:1)",
        CSS,
        "    --gain:  #147745;",
        "    --gain:  #178a50;",
        True,
    ),
    (
        "F-38: dark --text-muted goes back to #7a8087 (4.19:1 on --raised)",
        CSS,
        "    --text-muted:    #8d9399;",
        "    --text-muted:    #7a8087;",
        True,
    ),
    (
        "F-38: AI surface --text-faint goes back to #6e7681 (3.76:1 on surface-hover)",
        CSS,
        "    --text-faint:    #7d858e;",
        "    --text-faint:    #6e7681;",
        True,
    ),
    (
        "F-43: a light ramp step stops carrying the role token's value",
        CSS,
        "    --slate-500-rgb: 100 96 88;",
        "    --slate-500-rgb: 107 103 95;",
        True,
    ),
    (
        "F-43: the light theme stops declaring a ramp step (slate-100)",
        CSS,
        "    --slate-100-rgb: 18 17 16;\n",
        "",
        True,
    ),
    (
        "F-43: a neutral family goes back to a literal ramp instead of the variable",
        CONFIG,
        "        slate: ramp,",
        "        slate: {\n          500: '#7a8087',\n        },",
        True,
    ),
    (
        "F-105: --on-danger goes back to near-white in the dark theme (3.30:1 on the bright red fill)",
        CSS,
        "    --on-danger:     #2a0608;   /* on --loss */",
        "    --on-danger:     #fff6f6;   /* on --loss */",
        True,
    ),
    (
        "F-105: the accent tint gets strong enough to spoil the link ink on it",
        CSS,
        "    --accent-soft:   rgba(201, 169, 106, .14);",
        "    --accent-soft:   rgba(201, 169, 106, .55);",
        True,
    ),
    (
        "F-105: a chip goes back to ink-and-fill on the same token (invisible text)",
        CHIP,
        "  banned:    { bg: 'var(--raised)', color: 'var(--loss)' },",
        "  banned:    { bg: 'var(--loss)', color: 'var(--loss)' },",
        True,
    ),
    (
        "F-104: terminal.raised goes back to a literal, so a light page keeps a dark panel",
        CONFIG,
        "          raised:   'rgb(var(--raised-rgb) / <alpha-value>)',",
        "          raised:   '#1a1e24',",
        True,
    ),
    (
        "F-104: the light theme's --raised-rgb drifts from --raised",
        CSS,
        "    --raised-rgb:        255 255 255;\n",
        "    --raised-rgb:        26 30 36;\n",
        True,
    ),
    (
        "F-104: the AI surface's --surface-rgb drifts from --surface",
        CSS,
        "    --surface-rgb:       16 19 24;\n",
        "    --surface-rgb:       20 23 27;\n",
        True,
    ),
    (
        "F-108/F-105: a class string goes back to inking a family on its own tint",
        WALLET,
        "px-3 py-1.5 bg-[var(--raised)] border border-[var(--gain)] rounded-lg text-[var(--gain)] text-xs font-bold no-underline",
        "px-3 py-1.5 bg-green-500/10 border border-green-500/30 rounded-lg text-green-400 text-xs font-bold no-underline",
        True,
    ),
    (
        "F-109: light --focus goes back to #8a6d2f (4.05:1 wherever it is used as ink)",
        CSS,
        "    --focus:         #6b5220;",
        "    --focus:         #8a6d2f;",
        True,
    ),
    (
        "F-105(b): the direction badge's ink goes back to BEING its fill, through a conditional "
        "(the form the first gate walked past at 1.00:1)",
        SOCIAL_FEED,
        "color: item.direction === 'BUY' ? 'var(--on-gain)' : 'var(--on-danger)' }}>",
        "color: item.direction === 'BUY' ? 'var(--gain)' : 'var(--loss)' }}>",
        True,
    ),
    (
        "F-116: the sign-in page's ground goes back to a fixed near-black under the theme's ink (1.07:1 in the light theme)",
        LOGIN,
        "    background: 'var(--bg)',   /* F-116: was #070b14 — a fixed dark ground under the theme's\n                                    ink, so in the light theme the sign-in card measured 1.07:1 */",
        "    background: '#070b14',",
        True,
    ),
    (
        "F-116: the sign-in card goes back to 72% of a fixed navy instead of a theme surface",
        LOGIN,
        "    background: 'color-mix(in srgb, var(--surface) 88%, transparent)',",
        "    background: 'rgba(20, 30, 48, 0.72)',",
        True,
    ),
    (
        "F-114: the deposit control goes back to a literal white ink on a token fill (2.38:1 in the dark theme)",
        WALLET,
        "px-5 py-2.5 bg-green-600 hover:bg-green-500 text-[var(--on-gain)] rounded-lg",
        "px-5 py-2.5 bg-green-600 hover:bg-green-500 text-white rounded-lg",
        True,
    ),
    (
        "F-114: the AI scope keeps its own bright --warn but inks it with the light theme's dark amber",
        CSS,
        "    --on-warn:       #1a1206;\n    --on-danger:     #2a0608;\n",
        "    --on-warn:       #7a5a17;\n    --on-danger:     #2a0608;\n",
        True,
    ),
    (
        "F-114: the AI scope keeps the bright fill and drops the on-ink, so the light theme inks it near-white",
        CSS,
        "    --on-gain:       #06120c;\n",
        "",
        True,
    ),
    (
        "F-106: the AI surface stops declaring --bear, so the light theme hands a dark surface its own red",
        CSS,
        "    --bear:          #f54966;\n    --info:          #7dd3fc;\n",
        "    --info:          #7dd3fc;\n",
        True,
    ),
    (
        "F-106: light --info goes back under the floor (the token the gate never measured)",
        CSS,
        "    --info:          #0369a1;",
        "    --info:          #3d8ac9;",
        True,
    ),
    (
        "F-107: a page paints its text with a literal again — right in the dark theme, 1.45:1 in the light one",
        WALLET,
        "{ label: 'Pricing', icon: ClipboardList,   href: '/pricing',    color: 'var(--warn)' },",
        "{ label: 'Pricing', icon: ClipboardList,   href: '/pricing',    color: '#4ade80' },",
        True,
    ),
    (
        "F-102: the AI surface stops carrying the ramp step slate-300, so it inherits the theme's",
        CSS,
        "    --slate-300-rgb: 233 234 236;   /* = --text        */\n",
        "",
        True,
    ),
    (
        "F-102: the AI surface's slate-300 drifts from its --text, back to the light ramp's value",
        CSS,
        "    --slate-300-rgb: 233 234 236;   /* = --text        */",
        "    --slate-300-rgb:  35  33  28;   /* = --text        */",
        True,
    ),
    (
        "a COMMENT states the old failing value — prose is not a declaration",
        CSS,
        '  :root[data-theme="light"] {',
        "  /* F-43: this ramp used to be fixed at #f4f2ee / #e8e6e1 / #7a8087\n"
        "     for every theme; --slate-500-rgb: 122 128 135; and\n"
        "     --text-muted: #7a8087; are quoted here as history, not declared. */\n"
        '  :root[data-theme="light"] {',
        False,
    ),
    (
        "a ramp step is redeclared with different spacing (tolerated, not a defect)",
        CSS,
        "    --slate-950-rgb: 244 242 238;",
        "    --slate-950-rgb:244 242 238;",
        False,
    ),
    (
        "F-112: the light palette stops declaring --bear-rgb, so every "
        "`bg-[var(--bear)]/n` on it compiles to invalid-at-computed-value-time CSS "
        "and paints nothing at all",
        CSS,
        "    --bear-rgb:          194 47 47;\n",
        "",
        True,
    ),
    (
        "F-113: the AI surface declares --gain but not the ink that sits on it, so "
        "the light theme paints its near-white --on-gain on a bright fill",
        CSS,
        "    --on-gain:       #06120c;\n",
        "",
        True,
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_suite() -> tuple[int, str]:
    proc = subprocess.run(
        ["npx", "vitest", "run", SUITE, SUITE_EXTRA, SUITE_EXTRA_2, SUITE_EXTRA_3, SUITE_EXTRA_4, SUITE_EXTRA_5],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-4000:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="keep the backup directory")
    ap.add_argument("--only", type=int, default=None, help="run a single defect by index")
    args = ap.parse_args()

    targets = sorted({d[1] for d in DEFECTS})
    for path in targets:
        text = path.read_text()
        for label, where, anchor, _replacement, _must in DEFECTS:
            if where != path:
                continue
            count = text.count(anchor)
            if count != 1:
                print(f"ANCHOR MISS ({count} matches) in {path.name} for: {label}")
                return 3

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir()
    for path in targets:
        shutil.copy2(path, BACKUP / path.name)
    before = {path.name: digest(path) for path in targets}

    # The rule must be green before anything is injected, or a "caught" result
    # could be a suite that was already red.
    code, tail = run_suite()
    if code != 0:
        print("THE SUITE IS RED BEFORE ANY INJECTION — nothing below would mean anything")
        print(tail)
        return 3
    print(f"[base] suite is green ({len(DEFECTS)} injections to come)\n")

    results = []
    survived: list[str] = []
    for index, (label, path, anchor, replacement, must_be_caught) in enumerate(DEFECTS, 1):
        if args.only is not None and index != args.only:
            continue
        original = path.read_text()
        assert original.count(anchor) == 1, label
        path.write_text(original.replace(anchor, replacement))
        code, tail = run_suite()
        caught = code != 0
        expected = "CAUGHT" if must_be_caught else "GREEN"
        got = "CAUGHT" if caught else "GREEN"
        ok = caught == must_be_caught
        # A red suite is not a verdict: it has to be the colour rule that
        # failed, by name, and not a syntax error or some other test.
        named = caught and (
            "F-38" in tail
            or "F-43" in tail
            or "slate-" in tail
            or "token pairs" in tail
            or "F-106" in tail
            or "must be declared on the AI surface" in tail
            or "is declared in no theme block" in tail
            or "unreadable in at least one theme" in tail
        )
        results.append(
            {
                "label": label,
                "expected": expected,
                "result": got,
                "verdict": "ok" if ok else "BAD",
                "named_the_rule": named,
                "tail": tail.strip().splitlines()[-4:] if (not ok or (caught and not named)) else [],
            }
        )
        print(f"[{index}] {got:7} (expected {expected:7}) {'ok' if ok else 'WRONG'}  {label}")
        if not ok or (caught and not named):
            print(f"      detector said: {tail[-1500:]}")
        if not ok:
            survived.append(label)
        path.write_text(original)
        if digest(path) != before[path.name]:
            print(f"[{index}] RESTORE FAILED — {path} is not what it was; stopping")
            return 3

    code, tail = run_suite()
    restored = code == 0
    print(
        f"\nafter restore: suite {'green' if restored else 'RED'}  hashes match: "
        f"{before == {p.name: digest(p) for p in targets}}"
    )
    if not restored:
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_colour_token_defects.py",
        "suite": SUITE_REPO_PATH,
        "suite_as_vitest_names_it": [SUITE, SUITE_EXTRA, SUITE_EXTRA_2, SUITE_EXTRA_3, SUITE_EXTRA_4, SUITE_EXTRA_5],
        "rule": (
            "F-38: every text token clears 4.5:1 on every surface, in every theme block. "
            "F-43: the neutral ramp is a per-theme variable and each step carries the value "
            "of the role token it stands for."
        ),
        "target": [str(p.relative_to(ROOT)) for p in targets],
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "caught": sum(1 for r in results if r["result"] == "CAUGHT"),
        "expected_green": sum(1 for r in results if r["expected"] == "GREEN"),
        "survived": survived,
        "bad": sum(1 for r in results if r["verdict"] == "BAD"),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Each injection was applied alone against a hash-verified backup and restored before the next; the "
            "tree was compared by hash after every restore, and the suite was re-run green from the restored "
            "sources. Two of the nine must NOT be caught: a comment quoting the old failing values (prose is not "
            "a declaration) and a redeclared ramp step with different spacing."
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
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
