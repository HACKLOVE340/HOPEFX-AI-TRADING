#!/usr/bin/env python3
"""Apply an approved, resolved security delta without changing unrelated runtime pins.

Resolve the complete requirements graph for the production Python target first,
constraining every non-approved version to the previous lock. Pass that generated
result here. This is not a resolver or permission to hand-edit a lock: it refuses
missing/extra packages, unrelated version changes and downgrades. It preserves
platform markers/comments from the existing cross-platform install contract.
"""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path
import re

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


class UnsafeDelta(ValueError):
    pass


def pins(text: str) -> dict[str, str]:
    result = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        req = Requirement(line.strip())
        specs = list(req.specifier)
        if len(specs) != 1 or specs[0].operator != "==":
            raise UnsafeDelta(f"non-exact requirement: {req.name}")
        name = canonicalize_name(req.name)
        if name in result:
            raise UnsafeDelta(f"duplicate pin: {name}")
        result[name] = specs[0].version
    return result


def merge_resolved_delta(original: str, resolved: str, approved: set[str]) -> str:
    old, new = pins(original), pins(resolved)
    approved = {canonicalize_name(n) for n in approved}
    if not approved or not approved <= old.keys():
        raise UnsafeDelta("approved targets must name existing locked packages")
    if old.keys() != new.keys():
        raise UnsafeDelta("resolved package set changed; needs a full reviewed regeneration")
    changed = {n for n in old if old[n] != new[n]}
    if not changed or not changed <= approved:
        raise UnsafeDelta(f"unexpected version changes: {sorted(changed - approved)}")
    if any(Version(new[n]) <= Version(old[n]) for n in changed):
        raise UnsafeDelta("a security delta must not downgrade a package")
    lines = []
    for raw_line in original.splitlines(keepends=True):
        line = raw_line
        if line.strip() and not line.lstrip().startswith("#"):
            req = Requirement(line.strip())
            name = canonicalize_name(req.name)
            if name in changed:
                line, replacements = re.subn(r"(==)[^\s;]+", lambda m: m[1] + new[name], line, count=1)
                if replacements != 1:
                    raise UnsafeDelta(f"could not update pin: {name}")
        lines.append(line)
    return "".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, default=Path("requirements.lock"))
    parser.add_argument("--resolved", type=Path, required=True)
    parser.add_argument("--package", action="append", required=True)
    args = parser.parse_args()
    try:
        updated = merge_resolved_delta(args.lock.read_text(), args.resolved.read_text(), set(args.package))
    except (UnsafeDelta, OSError, ValueError) as exc:
        print(f"REFUSED: {exc}")
        return 1
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=args.lock.parent, prefix=f".{args.lock.name}.", delete=False
        ) as file:
            temporary = Path(file.name)
            file.write(updated)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, args.lock.stat().st_mode & 0o777)
        os.replace(temporary, args.lock)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"Updated only the approved resolved pins: {', '.join(args.package)}; other versions and markers retained")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
