# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CLI: ``python -m hopefx_runner serve --secret-file ... --datasets-root ...``.

Every setting arrives as an argument or a file. The runner deliberately reads no
``AI_JOB_RUNNER_*`` variable: those name the *control plane's* view of where the
runner is, and a trust domain that configures itself from the other side's
environment is configured by the other side.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .service import RunnerConfig, serve

DEFAULT_STATE_DIR = Path("var") / "runner-state"


def _secret(args: argparse.Namespace) -> str:
    if args.secret_file:
        path = Path(args.secret_file)
        if not path.is_file():
            raise SystemExit(f"--secret-file {path} does not exist; a runner with no secret will not serve")
        value = path.read_text(encoding="utf-8").strip()
        if not value:
            raise SystemExit(f"--secret-file {path} is empty")
        return value
    value = os.environ.get("HOPEFX_RUNNER_SECRET", "").strip()
    if not value:
        raise SystemExit(
            "no shared secret: pass --secret-file, or set HOPEFX_RUNNER_SECRET. The runner refuses to "
            "start without one, because serving without authentication is not a configuration this "
            "component supports."
        )
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hopefx_runner", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    mine = Path(__file__).resolve().parents[1]
    serve_parser = sub.add_parser("serve", help="start the bounded runner")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8770)
    serve_parser.add_argument("--secret-file", default=None, help="file containing the shared secret")
    serve_parser.add_argument(
        "--state-dir", default=str(DEFAULT_STATE_DIR), help="where job records and artifacts live"
    )
    serve_parser.add_argument(
        # `mine` is execution-kits/runner, so the repository root is two levels up.
        # The approved snapshots live in <repo>/data, not inside the runner's own
        # directory; pointing at execution-kits/data would resolve every pin to a
        # missing file.
        "--datasets-root",
        default=str(mine.parents[1] / "data"),
        help="read-only root holding the approved snapshots (default: <repo>/data)",
    )
    serve_parser.add_argument("--max-concurrent-jobs", type=int, default=2)
    serve_parser.add_argument("--address-space-bytes", type=int, default=2 * 1024**3)

    catalog_parser = sub.add_parser("catalog", help="print the runner's catalogue and exit")
    catalog_parser.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "catalog":
        import json

        from .release import RunnerCatalog

        surface = RunnerCatalog(mine).surface()
        if args.json:
            print(json.dumps(surface, indent=2, default=str))
        else:
            for entry in surface["kits"]:
                for version in entry["versions"]:
                    print(
                        f"{entry['kit']:<14} {version['version']:<9} "
                        f"runnable={version['runnable']!s:<5} review={version['security_review']:<9} "
                        f"digest_agrees={version['handler_digest_agrees']!s:<5} handler={version['handler_digest'][:12] if version['handler_digest'] else '-'}"
                    )
        return 0

    config = RunnerConfig(
        secret=_secret(args),
        state_dir=Path(args.state_dir),
        datasets_root=Path(args.datasets_root),
        runner_root=mine,
        host=args.host,
        port=args.port,
        max_concurrent_jobs=args.max_concurrent_jobs,
        address_space_bytes=args.address_space_bytes,
    )
    serve(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
