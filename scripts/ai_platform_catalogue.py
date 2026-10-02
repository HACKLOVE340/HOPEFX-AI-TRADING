#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build the page catalogue the AI assistant answers "what does this app have" from.

The assistant had no idea what the platform contained. Asked about a page, it
either guessed or said it knew nothing about "this platform" — the owner's
words. The frontend already knows, exactly, in two files:

* ``frontend/src/components/sidebar/navConfig.ts`` — every destination, its
  label, group, hub, plan and whether it is admin-only;
* ``frontend/src/components/sidebar/navDescriptions.ts`` — one sentence per
  destination, written from the reader's side.

Parsing TypeScript at request time would make the backend depend on frontend
source being present in the image. So this script derives a JSON snapshot,
committed at ``ai/assistant/platform_pages.json``, and ``--check`` fails when
the snapshot no longer matches the source — the same ratchet shape as every
other derived artefact here, so a renamed page cannot leave the assistant
describing one that is gone.

Usage::

    python scripts/ai_platform_catalogue.py           # print what would be written
    python scripts/ai_platform_catalogue.py --write   # regenerate the snapshot
    python scripts/ai_platform_catalogue.py --check   # exit 1 when it is stale
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAV_CONFIG = ROOT / "frontend/src/components/sidebar/navConfig.ts"
NAV_DESCRIPTIONS = ROOT / "frontend/src/components/sidebar/navDescriptions.ts"
SNAPSHOT = ROOT / "ai/assistant/platform_pages.json"

_ITEM = re.compile(r"\{\s*path:\s*'(?P<path>/[^']*)'\s*,\s*label:\s*'(?P<label>[^']*)'(?P<rest>[^}]*)\}")
_FIELD = re.compile(r"(?P<key>group|plan|hub|adminOnly|superAdminOnly)\s*:\s*(?:'(?P<s>[^']*)'|(?P<b>true|false))")
_HUB = re.compile(
    r"id:\s*'(?P<id>[a-z]+)'\s*,\s*path:\s*'(?P<path>/[^']*)'\s*,\s*label:\s*'(?P<label>[^']*)'\s*,\s*"
    r"description:\s*'(?P<description>(?:[^'\\]|\\.)*)'"
)
_DESCRIPTION = re.compile(r"'(?P<path>/[^']*)'\s*:\s*'(?P<text>(?:[^'\\]|\\.)*)'")


def _unescape(text: str) -> str:
    return text.replace("\\'", "'")


def build() -> dict:
    """The catalogue as data. Deterministic: same source, same bytes."""
    nav = NAV_CONFIG.read_text(encoding="utf-8")
    descriptions = {
        m["path"]: _unescape(m["text"]) for m in _DESCRIPTION.finditer(NAV_DESCRIPTIONS.read_text(encoding="utf-8"))
    }

    hubs = [
        {"id": m["id"], "path": m["path"], "label": m["label"], "description": _unescape(m["description"])}
        for m in _HUB.finditer(nav)
    ]

    pages: list[dict] = []
    seen: set[str] = set()
    for m in _ITEM.finditer(nav):
        path = m["path"]
        if path in seen:
            continue
        seen.add(path)
        fields: dict[str, object] = {}
        for f in _FIELD.finditer(m["rest"]):
            fields[f["key"]] = f["s"] if f["s"] is not None else f["b"] == "true"
        access = "superadmin" if fields.get("superAdminOnly") else "admin" if fields.get("adminOnly") else "user"
        pages.append(
            {
                "path": path,
                "label": _unescape(m["label"]),
                "group": fields.get("group", ""),
                "hub": fields.get("hub", ""),
                "plan": fields.get("plan", "") if access == "user" else "",
                "access": access,
                "description": descriptions.get(path, ""),
            }
        )

    return {
        "_generated_by": "scripts/ai_platform_catalogue.py — do not edit by hand; run with --write",
        "hubs": hubs,
        "pages": pages,
    }


def render(catalogue: dict) -> str:
    return json.dumps(catalogue, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="regenerate the committed snapshot")
    mode.add_argument("--check", action="store_true", help="exit 1 when the snapshot is stale")
    args = parser.parse_args(argv)

    fresh = render(build())
    if args.write:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(fresh, encoding="utf-8")
        print(f"wrote {SNAPSHOT.relative_to(ROOT)} ({len(json.loads(fresh)['pages'])} pages)")
        return 0
    if args.check:
        current = SNAPSHOT.read_text(encoding="utf-8") if SNAPSHOT.exists() else ""
        if current != fresh:
            print(
                f"{SNAPSHOT.relative_to(ROOT)} is stale against navConfig.ts / navDescriptions.ts.\n"
                "Run: python scripts/ai_platform_catalogue.py --write",
                file=sys.stderr,
            )
            return 1
        print(f"{SNAPSHOT.relative_to(ROOT)} matches the navigation source ({len(json.loads(fresh)['pages'])} pages)")
        return 0
    sys.stdout.write(fresh)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
