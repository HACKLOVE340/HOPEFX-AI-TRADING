"""Unit tests for scripts/frontend_reachability.py classification rules."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "frontend_reachability.py"
_spec = importlib.util.spec_from_file_location("frontend_reachability", _SCRIPT)
assert _spec and _spec.loader
fr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fr)


def _tree(tmp_path: Path, files: dict[str, str]) -> dict[Path, str]:
    """Build a fake frontend/src tree keyed by resolved absolute paths."""
    out = {}
    for rel, text in files.items():
        out[(fr.SRC / rel).resolve()] = text
    return out


def test_code_only_strips_comments_but_keeps_urls() -> None:
    text = "// place uses X\nconst u = 'https://example.com'; /* X */ const y = X;\n"
    code = fr.code_only(text)
    assert "place" not in code
    assert "https://example.com" in code
    assert code.count("X") == 1


@pytest.mark.parametrize(
    "body",
    [
        "export const COLLAPSE_ABOVE = 3;\n",  # only its own declaration
        "// COLLAPSE_ABOVE is documented here\nexport const COLLAPSE_ABOVE = 3;\n",  # comment only
    ],
)
def test_declaration_and_comment_mentions_are_not_uses(body: str) -> None:
    files = _tree(None, {"hub/def.ts": body, "main.tsx": "import './hub/def';\n"})
    reached = set(files)
    verdict, _ = fr.classify("COLLAPSE_ABOVE", "hub/def.ts", files, reached)
    assert verdict == "dead-symbol"


def test_use_from_reached_declaration_counts() -> None:
    files = _tree(
        None,
        {
            "hub/def.ts": "export const X = 3;\nexport function place() { return X; }\n",
            "main.tsx": "import { place } from './hub/def';\nplace();\n",
        },
    )
    reached = set(files)
    verdict, _ = fr.classify("X", "hub/def.ts", files, reached)
    assert verdict == "used-in-reached-code"


def test_use_only_from_unreached_declaration_is_not_live() -> None:
    files = _tree(
        None,
        {
            "hub/def.ts": "export const X = 3;\nexport function later() { return X; }\n",
            "main.tsx": "console.log(1);\n",
        },
    )
    reached = set(files)
    verdict, _ = fr.classify("X", "hub/def.ts", files, reached)
    assert verdict == "used-in-unreached-code"
