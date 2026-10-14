#!/usr/bin/env python3
"""Hardcoded `redis://localhost` defaults in production code may only decrease.

## Why this exists (F-33)

`cache/redis_client.py` resolves Redis in one place and treats an unset `REDIS_URL` as
*no Redis configured*. Thirty-six call sites did not: each wrote

    os.getenv("REDIS_URL", "redis://localhost:6379/0")

so with `REDIS_URL` unset the caller silently talked to loopback, and a client built from
a bare `os.getenv` bypassed the module's TLS rule and password injection as well. The
register asks for "a grep/lint test that no module reads REDIS_URL with a hardcoded
default outside the shared client"; this is that test's data, kept as a ratchet rather
than an aspiration, with `frontend_colour_ratchet.py`'s semantics:

    recorded + fewer sites than recorded  -> passes (progress)
    recorded + same count                 -> passes
    recorded + MORE sites                 -> blocks
    NOT recorded + any site               -> blocks (a new file is where new debt arrives)
    recorded + zero sites now             -> BLOCKS, with one instruction: delete the line.
                                             An entry that no longer describes anything is
                                             how a ratchet quietly stops being one.
    recorded + zero sites across ALL files -> passes, and the ratchet becomes zero-tolerance
                                             (F-33 closed 2026-10-14: 26 sites → 0). The
                                             baseline file stays, empty, so that the next
                                             `os.getenv("REDIS_URL", "redis://localhost...")`
                                             is blocked on arrival rather than adopted.

## Usage

    python scripts/redis_url_ratchet.py --report   # counts, as JSON
    python scripts/redis_url_ratchet.py --adopt    # write the baseline
    python scripts/redis_url_ratchet.py --check    # the gate

Callers that need a URL now have `cache.redis_client.redis_url_for_clients()`, which never
invents a host, applies the TLS rule and the password exactly as `get_redis` does, and
returns `""` when nothing is configured. Conversions are per-site: a site that receives
`""` must degrade rather than hand it to `from_url`, which is why this file counts sites
instead of pretending a codemod finished the job.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# The defect, not "mentions localhost": an env read whose default is a loopback URL.
PATTERN = re.compile(
    r"""os\.getenv\(\s*["']REDIS_URL["']\s*,\s*["'](?:redis|rediss)://(?:localhost|127\.0\.0\.1|\[::1\])""",
)

SCANNED_SUFFIXES = (".py",)
SKIP_DIRS = {".venv", "venv", "__pycache__", ".git", "node_modules", "audit-2026-10", ".mypy_cache"}

BASELINE_REL = Path("docs") / "REDIS_URL_DEBT.json"


SELF = Path(__file__).resolve()

# A pattern inside a comment or a docstring is prose — the file that explains this
# defect must be able to quote it. (The first version of this scanner counted its own
# docstring and the canonical module's new docstring as defects: 38 instead of 36.)
DOCSTRING = re.compile(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'')


def strip_prose(text: str) -> str:
    """Blank comments and docstrings, preserving offsets."""
    out = DOCSTRING.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    return re.sub(r"(?m)#[^\n]*", lambda m: " " * len(m.group(0)), out)


def _iter_sources(root: Path):
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        # a test may exercise the defect; production code may not contain it
        if "/tests/" in f"/{rel}" or rel.startswith("tests/") or path.name.startswith("test_"):
            continue
        yield rel, path


def count_sites(root: Path) -> dict[str, int]:
    """Relative path -> number of hardcoded-loopback REDIS_URL reads, omitting zeroes."""
    counts: dict[str, int] = {}
    for rel, path in _iter_sources(root):
        if path.resolve() == SELF:
            continue  # this file quotes the defect on purpose
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        n = len(PATTERN.findall(strip_prose(text)))
        if n:
            counts[rel] = n
    return counts


def load_baseline(root: Path) -> dict[str, int]:
    path = root / BASELINE_REL
    if not path.exists():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")).get("files", {}))


def write_baseline(root: Path, counts: dict[str, int]) -> None:
    path = root / BASELINE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    total = sum(counts.values())
    path.write_text(
        json.dumps(
            {
                "note": (
                    "Sites reading REDIS_URL with a hardcoded loopback default, per file. "
                    "May only decrease: see scripts/redis_url_ratchet.py and FINDINGS F-33. "
                    "Empty means the debt reached zero on 2026-10-14; the file is kept so "
                    "that a new site blocks on arrival (zero-tolerance), not so that it can "
                    "be adopted back in."
                ),
                "count": total,
                "files": dict(sorted(counts.items())),
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"redis_url_ratchet: adopted {total} site(s) across {len(counts)} file(s)")


def check(root: Path) -> int:
    counts = count_sites(root)
    baseline = load_baseline(root)
    problems: list[str] = []

    # An absent baseline and an empty one mean different things. Absent: nobody has
    # recorded the debt, so --adopt is owed. Empty: the debt is zero and the ratchet is
    # now zero-tolerance — any site at all is a new one, and `rel not in baseline`
    # below blocks it.
    if not baseline and not (root / BASELINE_REL).exists():
        print("redis_url_ratchet: no baseline — run --adopt once, and read it before you do")
        return 1

    for rel, n in sorted(counts.items()):
        if rel not in baseline:
            problems.append(f"{rel}: {n} site(s) and no baseline entry — a new file is where new debt arrives")
        elif n > baseline[rel]:
            problems.append(f"{rel}: {n} sites, baseline {baseline[rel]}")
    for rel, n in sorted(baseline.items()):
        if counts.get(rel, 0) == 0:
            problems.append(
                f"{rel}: no hardcoded-loopback site left (baseline {n}) — delete its line from "
                f"{BASELINE_REL.as_posix()}; an entry that no longer describes anything is how a ratchet "
                "quietly stops being one"
            )

    if problems:
        print("redis_url_ratchet: BLOCKS")
        for p in problems:
            print("   ", p)
        print("   use cache.redis_client.redis_url_for_clients() at the converted site")
        return 1

    total = sum(counts.values())
    print(
        f"redis_url_ratchet: {total} site(s) across {len(counts)} file(s) "
        f"(baseline {sum(baseline.values())} across {len(baseline)})"
    )
    if total == 0 and not baseline:
        print("redis_url_ratchet: zero-tolerance — REDIS_URL has one source; any new site blocks")
    elif total < sum(baseline.values()):
        print(f"redis_url_ratchet: {sum(baseline.values()) - total} converted — run --adopt to bank the progress")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--report", action="store_true")
    group.add_argument("--adopt", action="store_true")
    group.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()

    if args.report:
        counts = count_sites(root)
        print(json.dumps({"count": sum(counts.values()), "files": dict(sorted(counts.items()))}, indent=1))
        return 0
    if args.adopt:
        write_baseline(root, count_sites(root))
        return 0
    return check(root)


if __name__ == "__main__":
    sys.exit(main())
