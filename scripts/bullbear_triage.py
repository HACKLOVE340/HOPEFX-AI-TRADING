"""Triage: which files use bull/bear colour, and do they also show a sign or arrow?

Heuristic only. A file with no sign hints may still carry direction in a label
or a nearby component, so each row needs a look before it is called a fault.
Run from anywhere inside the repository.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
listed = subprocess.run(
    [
        "git",
        "grep",
        "-l",
        "-E",
        r"var\(--bull\)|var\(--bear\)|text-bull|text-bear|bg-bull|bg-bear",
        "--",
        "frontend/src/*.tsx",
    ],
    cwd=ROOT,
    capture_output=True,
    text=True,
    check=False,
).stdout.split()
files = [f for f in listed if "test" not in f]

colour_re = re.compile(r"var\(--bull\)|var\(--bear\)|text-bull|text-bear|bg-bull|bg-bear")
sign_re = re.compile(
    r"[▲▼↑↓]|\bsigned\b|fmtSigned|toFixed|\barrow\b|\bdirection\b|\bside\b|\bBUY\b|\bSELL\b|\bLONG\b|\bSHORT\b",
    re.IGNORECASE,
)

rows = []
for name in files:
    with (ROOT / name).open(encoding="utf-8") as handle:
        text = handle.read()
    rows.append((len(sign_re.findall(text)), len(colour_re.findall(text)), name))

rows.sort()
for signs, colours, name in rows:
    print(f"{signs:4} sign-hints  {colours:3} colour uses  {name}")
print(f"\n{len(rows)} files; {sum(1 for r in rows if r[0] == 0)} with no sign hint at all")
