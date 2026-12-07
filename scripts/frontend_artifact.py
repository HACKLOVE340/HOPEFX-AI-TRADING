#!/usr/bin/env python3
"""One declaration of the built frontend, derived rather than restated.

F-32: five places described where the frontend build goes and only two of them
were true. `npm run build` run from `frontend/` writes `<repo>/static` (measured:
`vite.config.ts` has `outDir: '../static'`, and the server mounts `static/`), yet
`frontend/production-artifact.json` said `frontend/dist/`, `app.py` published
`CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"`, and
`deployments/docker/Dockerfile` copied `/frontend/dist` — a path that build never
creates, so the image would ship with no web application at `/`.

The guard that was supposed to catch this asserted the wrong path *as the
contract* (`deployments/verify_frontend_surfaces.py` required the literal string
`CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"`), which is why it could never
fail. That is the pattern these checks exist to prevent, and it is why this
module **derives** the answer from the two files that actually decide it:

  * `frontend/vite.config.ts` → `build.outDir`, resolved against the config's own
    directory. This is what the compiler writes.
  * `core/page_routes.py` → the directory the application mounts.

Every other declaration is then compared against that pair. A declaration that
disagrees is named, with what it says and what is true — so the failure message
is the fix instruction.

Usage:
    python scripts/frontend_artifact.py                # check the repository
    python scripts/frontend_artifact.py --require-build-output
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

VITE_CONFIG = "frontend/vite.config.ts"
MANIFEST = "frontend/production-artifact.json"
PAGE_ROUTES = "core/page_routes.py"
APP_PY = "app.py"
ROOT_DOCKERFILE = "Dockerfile"
DEPLOY_DOCKERFILE = "deployments/docker/Dockerfile"

_OUT_DIR = re.compile(r"""outDir\s*:\s*['"]([^'"]+)['"]""")
_MOUNTED_DIR = re.compile(r"""_frontend_dist\s*=\s*_root\s*/\s*['"]([^'"]+)['"]""")
_ARTIFACT_CONST = re.compile(r"""CANONICAL_FRONTEND_ARTIFACT\s*=\s*['"]([^'"]+)['"]""")


class Missing(Exception):
    """A file the derivation depends on is absent or unparseable."""


def _read(root: Path, relative: str) -> str:
    try:
        return (root / relative).read_text(encoding="utf-8")
    except OSError as exc:
        raise Missing(relative) from exc


def build_out_dir(root: Path) -> str:
    """`outDir` from the Vite config, as written (relative to the config's dir)."""
    source = _read(root, VITE_CONFIG)
    matches = _OUT_DIR.findall(source)
    if len(matches) != 1:
        # Fail closed. Two candidates means a human decides which one is real;
        # picking the first would be the same class of mistake as the guard that
        # could not fail.
        raise Missing(f"{VITE_CONFIG}: expected exactly one outDir, found {len(matches)} {matches!r}")
    return matches[0]


def built_directory(root: Path) -> str:
    """Repo-relative directory the build actually writes, e.g. `static`."""
    out_dir = build_out_dir(root)
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(VITE_CONFIG), out_dir))
    if resolved.startswith(".."):
        raise Missing(f"{VITE_CONFIG}: outDir {out_dir!r} resolves outside the repository")
    return resolved


def mounted_directory(root: Path) -> str:
    """Repo-relative directory the application serves the SPA from."""
    source = _read(root, PAGE_ROUTES)
    matches = _MOUNTED_DIR.findall(source)
    if len(matches) != 1:
        raise Missing(f"{PAGE_ROUTES}: expected exactly one _frontend_dist mount, found {len(matches)}")
    return matches[0].strip("/")


def artifact_constant(root: Path) -> str:
    """The path `app.py` publishes as the canonical artifact."""
    source = _read(root, APP_PY)
    matches = _ARTIFACT_CONST.findall(source)
    if len(matches) != 1:
        raise Missing(f"{APP_PY}: expected exactly one CANONICAL_FRONTEND_ARTIFACT, found {len(matches)}")
    return matches[0]


def _normalise(path: str) -> str:
    """A path compared by shape: POSIX, no trailing slash, no leading `./`."""
    cleaned = posixpath.normpath(path.replace("\\", "/"))
    return "" if cleaned == "." else cleaned.strip("/")


# ── Dockerfile stages ────────────────────────────────────────────────────────

_FROM_STAGE = re.compile(r"^FROM\s+\S+(?:\s+AS\s+(\S+))?\s*$", re.IGNORECASE | re.MULTILINE)
_WORKDIR = re.compile(r"^WORKDIR\s+(\S+)\s*$", re.IGNORECASE | re.MULTILINE)
_COPY_FROM = re.compile(r"^COPY\s+--from=(\S+)(?:\s+--chown=\S+)?\s+(\S+)\s+(\S+)\s*$", re.IGNORECASE | re.MULTILINE)


def _stages(dockerfile: str) -> list[dict]:
    """Each build stage: its name, its WORKDIRs and its COPY --from lines."""
    marks = list(_FROM_STAGE.finditer(dockerfile))
    stages = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(dockerfile)
        body = dockerfile[mark.end() : end]
        stages.append(
            {
                "name": mark.group(1) or f"<stage {index}>",
                "body": body,
                "workdirs": _WORKDIR.findall(body),
                "copies": [
                    {"from": m.group(1), "src": m.group(2), "dest": m.group(3)} for m in _COPY_FROM.finditer(body)
                ],
            }
        )
    return stages


def dockerfile_artifact_mismatches(root: Path, relative: str, built_dir: str, mount_dir: str) -> list[str]:
    """Check one Dockerfile: the COPY must name the path the build really writes.

    The builder stage runs `npm run build` with its own WORKDIR, so the artifact
    lands at `<workdir>/<outDir>` — for `WORKDIR /frontend` and
    `outDir: '../static'` that is `/static`, **not** `/frontend/dist`. This is
    resolved, not assumed, which is the whole point: the deployment Dockerfile's
    `/frontend/dist` is a path the build never creates.
    """
    errors: list[str] = []
    try:
        dockerfile = _read(root, relative)
    except Missing as exc:
        return [f"{relative}: missing ({exc.args[0]})"]

    stages = _stages(dockerfile)
    builders = [s for s in stages if "npm run build" in s["body"]]
    if not builders:
        return [f"{relative}: no stage runs `npm run build` — nothing would build the artifact"]

    out_dir = build_out_dir(root)
    for builder in builders:
        if not builder["workdirs"]:
            errors.append(
                f"{relative}: stage '{builder['name']}' runs npm run build but declares no WORKDIR, "
                f"so where {out_dir!r} lands cannot be resolved"
            )
            continue
        builder_workdir = builder["workdirs"][-1]
        produced = posixpath.normpath(posixpath.join(builder_workdir, out_dir))

        # A copy from under the builder's node_modules/ ships an installed dependency
        # (e.g. the presence page's local three.js), not the built artifact. It is
        # not what this gate derives, so it is neither a consumer nor a mismatch.
        # Anything else taken from the builder is still held to the artifact path.
        vendored_root = posixpath.normpath(posixpath.join(builder_workdir, "node_modules"))

        def _is_vendored(copy: dict, _root: str = vendored_root) -> bool:
            return _normalise(copy["src"]).startswith(_normalise(_root) + "/")

        consumers = [
            stage
            for stage in stages
            if any(copy["from"] == builder["name"] and not _is_vendored(copy) for copy in stage["copies"])
        ]
        if not consumers:
            errors.append(
                f"{relative}: stage '{builder['name']}' builds the frontend but no later stage "
                f"copies it out (expected a `COPY --from={builder['name']} {produced} …`)"
            )
            continue

        for consumer in consumers:
            workdir = consumer["workdirs"][-1] if consumer["workdirs"] else "/"
            for copy in consumer["copies"]:
                if copy["from"] != builder["name"] or _is_vendored(copy):
                    continue
                if _normalise(copy["src"]) != _normalise(produced):
                    errors.append(
                        f"{relative}: `COPY --from={builder['name']} {copy['src']}` names a path the "
                        f"build does not create; stage '{builder['name']}' runs npm run build with "
                        f"WORKDIR {builder_workdir} and outDir '{out_dir}', so the artifact is "
                        f"{produced}. Measured: that directory does not exist."
                    )
                destination = copy["dest"]
                if not destination.startswith("/"):
                    destination = posixpath.join(workdir, destination)
                expected_dest = posixpath.normpath(posixpath.join(workdir, mount_dir))
                if _normalise(destination) != _normalise(expected_dest):
                    errors.append(
                        f"{relative}: the artifact is copied to {copy['dest']} but the application "
                        f"serves {mount_dir}/ — expected `{expected_dest}`"
                    )
    return errors


# ── the check ────────────────────────────────────────────────────────────────


def check(root: Path | None = None, require_build_output: bool = False) -> list[str]:
    """Every declaration that disagrees with the derived pair, named."""
    root = root or REPO
    try:
        built = built_directory(root)
        mounted = mounted_directory(root)
    except Missing as exc:
        return [f"cannot derive the artifact path: {exc.args[0]}"]

    errors: list[str] = []

    if built != mounted:
        errors.append(
            f"the build writes '{built}' but the application serves '{mounted}' — one of "
            f"{VITE_CONFIG} or {PAGE_ROUTES} is wrong"
        )

    # frontend/production-artifact.json
    try:
        contract = json.loads(_read(root, MANIFEST))
        canonical = contract.get("canonical") or {}
        declared_output = _normalise(str(canonical.get("build_output", "")))
        declared_runtime = _normalise(str(canonical.get("runtime_artifact", "")))
        if declared_output != built:
            errors.append(
                f"{MANIFEST}: build_output is '{canonical.get('build_output')}' but the build writes '{built}'"
            )
        if declared_runtime != mounted:
            errors.append(
                f"{MANIFEST}: runtime_artifact is '{canonical.get('runtime_artifact')}' but the "
                f"application serves '{mounted}'"
            )
        if _normalise(str(canonical.get("source", ""))) != _normalise(posixpath.dirname(VITE_CONFIG)):
            errors.append(
                f"{MANIFEST}: source is '{canonical.get('source')}' but the Vite config lives in "
                f"'{posixpath.dirname(VITE_CONFIG)}/'"
            )
        # `build_command` is the entry point a deployer runs, not the expansion of
        # the script it names — comparing the two would be a false positive, since
        # `npm run build` legitimately expands to `tsc --noEmit && vite build`. What
        # matters is that the named script exists and still compiles the app.
        try:
            package = json.loads(_read(root, "frontend/package.json"))
            declared_command = str(canonical.get("build_command", "")).strip()
            scripts = package.get("scripts") or {}
            match = re.fullmatch(r"npm\s+run\s+(\S+)", declared_command)
            if not match:
                errors.append(
                    f"{MANIFEST}: build_command is '{declared_command}' — expected an "
                    f"`npm run <script>` entry point so the artifact is reproducible"
                )
            elif match.group(1) not in scripts:
                errors.append(
                    f"{MANIFEST}: build_command runs `npm run {match.group(1)}` but "
                    f"frontend/package.json defines no '{match.group(1)}' script "
                    f"(has: {sorted(scripts)})"
                )
            elif "vite build" not in str(scripts[match.group(1)]):
                errors.append(
                    f"{MANIFEST}: build_command runs '{match.group(1)}', which is "
                    f"'{scripts[match.group(1)]}' — it never invokes `vite build`, so the "
                    f"declared artifact would not be produced"
                )
        except (Missing, json.JSONDecodeError) as exc:
            errors.append(f"cannot check build_command: {exc}")
    except json.JSONDecodeError as exc:
        errors.append(f"{MANIFEST}: not valid JSON ({exc})")
    except Missing as exc:
        errors.append(f"{MANIFEST}: missing ({exc.args[0]})")

    # app.py
    try:
        declared = _normalise(artifact_constant(root))
        if declared != mounted:
            errors.append(
                f"{APP_PY}: CANONICAL_FRONTEND_ARTIFACT is '{declared}' but the application "
                f"serves '{mounted}' (this value is published to app.state.frontend_surface_contract)"
            )
    except Missing as exc:
        errors.append(f"{APP_PY}: {exc.args[0]}")

    # both Dockerfiles
    errors.extend(dockerfile_artifact_mismatches(root, ROOT_DOCKERFILE, built, mounted))
    errors.extend(dockerfile_artifact_mismatches(root, DEPLOY_DOCKERFILE, built, mounted))

    if require_build_output:
        entry = root / mounted / "index.html"
        if not entry.is_file():
            errors.append(
                f"no build output at '{mounted}/index.html' — run `npm run build` in frontend/ "
                f"before shipping, or the image serves an empty root"
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-build-output",
        action="store_true",
        help="also fail when the derived directory holds no build (no index.html)",
    )
    args = parser.parse_args(argv)

    errors = check(require_build_output=args.require_build_output)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(
        f"frontend artifact: one declaration — build and mount both '{built_directory(REPO)}'"
        + (", build output present" if args.require_build_output else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
