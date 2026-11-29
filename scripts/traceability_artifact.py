"""The on-disk layout of `artifacts/requirements_traceability.json`, in one place.

The matrix is committed, and the repository's large-file hook refuses an added
file over 500 KB. Written with `indent=2` it measured 726 KB; written compact it
was still 544 KB, because each row repeated up to six full test-file paths. So
the file stores every test path ONCE, in a sorted `paths` list, and each row's
`test_files` holds indexes into it.

This module is the only code that knows that. The generator calls `dump`; every
reader calls `load` or `expand`, and gets back exactly the row shape the
generator built (`test_files` as a list of paths). `expand(compact(p)) == p` is
pinned by tests/unit/test_traceability_artifact_format.py on the real artifact.

Format "hopefx.traceability/2":
    {"format": ..., "generated_by", "head", "totals",
     "paths": [sorted unique test paths],
     "requirements": [row, ...]}   # row["test_files"] is a list of ints
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FORMAT = "hopefx.traceability/2"


class TraceabilityFormatError(ValueError):
    """The artifact does not decode to the matrix shape."""


def compact(payload: dict[str, Any]) -> dict[str, Any]:
    """The on-disk form: test paths interned into one sorted list."""
    rows = payload.get("requirements") or []
    paths = sorted({p for row in rows for p in (row.get("test_files") or [])})
    index = {p: i for i, p in enumerate(paths)}
    out = {k: v for k, v in payload.items() if k != "requirements"}
    out["format"] = FORMAT
    out["paths"] = paths
    out["requirements"] = [{**row, "test_files": [index[p] for p in (row.get("test_files") or [])]} for row in rows]
    return out


def expand(stored: dict[str, Any]) -> dict[str, Any]:
    """The generator's shape, from the on-disk form (or from an old indented file)."""
    if not isinstance(stored, dict):
        raise TraceabilityFormatError(f"expected an object, got {type(stored).__name__}")
    if stored.get("format") != FORMAT:
        # The pre-2 layout already had full paths in each row.
        return stored
    paths = stored.get("paths")
    if not isinstance(paths, list):
        raise TraceabilityFormatError("format 2 artifact has no `paths` list")
    out = {k: v for k, v in stored.items() if k not in ("format", "paths", "requirements")}
    rows = []
    for row in stored.get("requirements") or []:
        try:
            files = [paths[i] for i in (row.get("test_files") or [])]
        except (IndexError, TypeError) as exc:
            raise TraceabilityFormatError(f"row {row.get('key')!r} cites a path index that does not exist") from exc
        rows.append({**row, "test_files": files})
    out["requirements"] = rows
    return out


def dumps(payload: dict[str, Any]) -> str:
    """Deterministic compact text: sorted keys, no whitespace, trailing newline."""
    return json.dumps(compact(payload), sort_keys=True, separators=(",", ":")) + "\n"


def loads(text: str) -> dict[str, Any]:
    return expand(json.loads(text))


def load(path: str | Path) -> dict[str, Any]:
    return loads(Path(path).read_text(encoding="utf-8"))
