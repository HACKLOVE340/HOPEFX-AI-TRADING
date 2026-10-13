#!/usr/bin/env python3
"""Gate: the built frontend has one declaration, and it is the true one (WP-09).

F-32 was a deployment-path defect that shipped because the guard *required* it:
three separate controls asserted `frontend/dist` as the contract, while
`npm run build` writes `static/` and the server mounts `static/`. A control that
cannot fail is not a control.

This gate derives the answer — `vite.config.ts`'s `outDir` resolved against the
config's directory, and the directory `core/page_routes.py` mounts — and then
compares every declaration against it: `frontend/production-artifact.json`,
`app.py`'s `CANONICAL_FRONTEND_ARTIFACT` (published to
`app.state.frontend_surface_contract`), and the `COPY --from=frontend-builder`
line in both Dockerfiles, resolved against each stage's own `WORKDIR`.

Deliberately **not** checked here: whether a build has been run. A CI gate can
run before the build step, and failing it for "no index.html yet" would train
people to ignore it. Use `python scripts/frontend_artifact.py
--require-build-output` where the build is expected to have happened.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts.frontend_artifact import built_directory, check, mounted_directory  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO,
        help=(
            "repository to check (default: this one). Exists so the gate can be run "
            "against a fixture with a defect injected into it — which is how its "
            "own ability to fail is demonstrated, rather than asserted."
        ),
    )
    args = parser.parse_args(argv)
    repo = args.root

    errors = check(repo)
    if errors:
        for error in errors:
            print(f"  ✗ {error}", file=sys.stderr)
        print(
            f"\n[gate-frontend-artifact] FAIL — {len(errors)} declaration(s) disagree with "
            f"the build and the mount",
            file=sys.stderr,
        )
        return 1

    print(
        f"[gate-frontend-artifact] PASS — build and mount both "
        f"'{built_directory(repo)}' (mounted as '{mounted_directory(repo)}/'); "
        f"manifest, app.py and both Dockerfiles agree"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
