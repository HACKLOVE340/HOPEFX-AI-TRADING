#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gate: nothing may make a route chunk eager, and the eager set must stay small.

## What this watches

`frontend/vite.config.ts` names chunks in `manualChunks`. Naming one after a
**route directory** is a trap: Rolldown puts shared modules into the chunk that first
imports them, so the moment the entry statically needs one symbol that the grouping
happened to place in `app-superadmin`, the entry gains a static import of that whole
chunk — and `index.html` modulepreloads it onto every page. The lazy() boundaries in
`src/App.tsx` still work, the build still succeeds, and the total bytes barely move,
so nothing else notices. 2026-11-17 measured 3,187 kB raw / 808 kB gzipped being
fetched before first paint, including a 1,490 kB superadmin bundle, on a tree whose
routing was correctly lazy.

## Two halves, deliberately different

1. **The shape check always runs.** A group whose `manualChunks` condition routes by
   `pages/` is refused, whether or not anyone has built. This is the half that fires
   in the pull request, where the bug is introduced.
2. **The payload check runs when a build exists.** It reports the measured eager
   total through `scripts/frontend_initial_payload.py` and refuses `--max-kb`
   overruns (default 1,600 kB raw: 54% headroom over the 1,060 kB this tree measures,
   and still far below the 3,187 kB that shipped). With no build it says UNMEASURED
   and passes — a CI gate that failed before its own build step would be trained away,
   which is the reasoning `gate_frontend_artifact.py` records for the same choice.
   `--require-build` inverts that for a job that has built.

Exit codes: 0 pass · 1 a real failure · 2 nothing checkable (no vite.config.ts).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts.frontend_initial_payload import measure

#: Chunks that group genuinely shared modules. These are safe, and were what the
#: removed route groups should have been: `app-panels` collects
#: `components/panels/**`, which many pages import and no route owns.
SHARED_GROUPS = frozenset({"app-panels", "app-ui"})

#: A condition mentioning one of these is naming a chunk after a route/lazy root.
ROUTE_MARKERS = ("'pages/", '"pages/')

_RETURN_LINE = re.compile(r"^\s*return\s*'([A-Za-z0-9_-]+)'\s*;\s*$")


def _manual_chunks_body(config_text: str) -> str | None:
    r"""The `manualChunks(id)` function body, brace-matched from the raw source.

    Deliberately NOT comment-stripped file-wide. The first version of this gate ran
    `/*.*?*/` over the config before parsing it, and the config contains the sentence
    "Only /api/status/* goes to the backend" inside a line comment — so `/*` matched
    there, ran to the next `*/` 5.6 kB later, and deleted the entire `manualChunks`
    body along the way. The gate then read an empty config and PASSed on a tree with
    the defect injected into it. A regex that guesses where comments start is the same
    class of bug this repository records as F255 (a scan that read docstrings as
    code); here it went the other direction and read code as a comment. Comments are
    skipped per line below, where the rule is exact: a line whose first two characters
    are `//` is not code.
    """
    start = config_text.find("manualChunks(")
    if start == -1:
        return None
    brace = config_text.find("{", start)
    if brace == -1:
        return None
    depth = 0
    for i in range(brace, len(config_text)):
        ch = config_text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return config_text[brace + 1 : i]
    return None


def route_named_groups(config_text: str) -> list[tuple[str, str]]:
    """Return (chunk name, offending condition fragment) for route-named groups.

    Reads the body as lines: a pending condition accumulates until the block's `return`
    names the chunk. An `if (` inside a commented-out line cannot register, because the
    line is dropped before it is read — which is the whole point of doing it this way
    rather than with one regex over the file.
    """
    body = _manual_chunks_body(config_text)
    if body is None:
        return []
    offenders: list[tuple[str, str]] = []
    cond: list[str] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        ret = _RETURN_LINE.match(line)
        if ret:
            name = ret.group(1)
            joined = " ".join(cond)
            cond = []
            if any(marker in joined for marker in ROUTE_MARKERS) and name not in SHARED_GROUPS:
                offenders.append((name, " ".join(joined.split())[:160]))
            continue
        if line.startswith("if ("):
            cond = [line[:-1].strip() if line.endswith("{") else line]
            continue
        if cond:
            cond.append(line.rstrip("{").strip())
    return offenders


def check(root: Path) -> tuple[list[str], bool]:
    """Return (errors, config_readable).

    An unreadable config is reported through the second value rather than as an
    error, because the caller must answer a different question: a defect found in
    the tree fails the gate (exit 1), while a tree this gate cannot read is
    UNVERIFIED (exit 2). Recording "cannot measure" as "measured bad" is how a gate
    gets ignored the first time it runs on an odd checkout.
    """
    config = root / "frontend" / "vite.config.ts"
    if not config.is_file():
        return [], False

    errors: list[str] = []
    for name, cond in route_named_groups(config.read_text(encoding="utf-8")):
        errors.append(
            f"manualChunks names '{name}' by route directory ({cond}) — a chunk that "
            "contains a module the entry needs is loaded by every page, so the whole "
            "route bundle becomes eager; group shared modules instead"
        )
    return errors, True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO,
        help=(
            "repository to check (default: this one). Exists so the gate can be run "
            "against a fixture with a defect injected into it — which is how its own "
            "ability to fail is demonstrated, rather than asserted."
        ),
    )
    parser.add_argument("--dist", default="static", help="built frontend directory, relative to --root")
    parser.add_argument("--max-kb", type=int, default=1600, help="eager raw budget in kB (0 disables the check)")
    parser.add_argument(
        "--require-build",
        action="store_true",
        help="fail when no build exists, for a job that is expected to have built",
    )
    args = parser.parse_args(argv)
    repo: Path = args.root

    errors, readable = check(repo)
    if not readable:
        print(
            "[gate-frontend-initial-payload] UNVERIFIED — frontend/vite.config.ts not found "
            f"under {repo}",
            file=sys.stderr,
        )
        return 2

    dist = Path(args.dist)
    if not dist.is_absolute():
        dist = repo / dist
    payload = measure(dist)
    if payload is None:
        if args.require_build:
            errors.append(f"--require-build was passed but no built index.html exists at {dist}")
        else:
            print(f"[gate-frontend-initial-payload] payload UNMEASURED — no build at {dist} (shape check still ran)")
    else:
        print(
            f"[gate-frontend-initial-payload] eager payload measured: "
            f"{len(payload.files)} files · {payload.raw_kb:,} kB raw · {payload.gzip_kb:,} kB gzipped"
        )
        if args.max_kb and payload.raw_kb > args.max_kb:
            errors.append(
                f"eager payload is {payload.raw_kb:,} kB raw, over the {args.max_kb:,} kB budget — "
                "find what the entry now preloads and stop grouping it by route"
            )

    if errors:
        for e in errors:
            print(f"  ✗ {e}", file=sys.stderr)
        print(f"\n[gate-frontend-initial-payload] FAIL — {len(errors)} problem(s)", file=sys.stderr)
        return 1

    print(
        "[gate-frontend-initial-payload] PASS — no route-named chunk groups; "
        + ("payload within budget" if payload else "payload not measurable here")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
