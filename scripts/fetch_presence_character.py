#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fetch the presence character (Rose) into frontend/public/presence/ and verify its sha256.

Owner choice 2026-11-30 (ADR 0066: CC0 VRM first). The file is 2.4 MB, over the
repository's large-file limit, so it is fetched, not committed; the path is
gitignored. The VRM's own metadata says CC0 (VRM 0.x ``licenseName: CC0``), and
the frontend re-checks both that licence and this sha256 before rendering it.
Nothing is written unless the downloaded bytes match the pin.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "frontend" / "public" / "presence" / "rose.vrm"


@dataclasses.dataclass(frozen=True)
class Pin:
    name: str
    url: str
    sha256: str
    size: int
    licence: str
    author: str
    collection: str
    registry: str


#: Rose, from Polygonal Mind's 100Avatars Round 1, listed CC0 by Open Source
#: Avatars and CC0 in the file's own VRM meta (read 2026-11-30).
ROSE = Pin(
    name="Rose",
    url="https://arweave.net/raw/Ea1KXujzJatQgCFSMzGOzp_UtHqB1pyia--U3AtkMAY",
    sha256="8e44e5638ffdf935e5d6fa990aa6cba428269f342f2db024c2961ee286a41e5f",  # pragma: allowlist secret
    size=2_400_964,
    licence="CC0-1.0",
    author="Polygonal Mind",
    collection="100Avatars Round 1 (100avatars-r1)",
    registry="https://www.opensourceavatars.com",
)


class PinMismatch(ValueError):
    """The downloaded bytes are not the pinned file."""


Opener = Callable[[str, float, int], bytes]


def _open(url: str, timeout: float, max_bytes: int) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 - pinned URL, content verified by sha256
        return resp.read(max_bytes)


def fetch(dest: Path = DEST, *, pin: Pin = ROSE, opener: Opener = _open, timeout: float = 60.0) -> Path:
    body = opener(pin.url, timeout, pin.size + 1)
    digest = hashlib.sha256(body).hexdigest()
    if len(body) != pin.size or digest != pin.sha256:
        raise PinMismatch(
            f"{pin.name}: got {len(body)} bytes sha256={digest}, pinned {pin.size} bytes sha256={pin.sha256}"
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(dest)
    return dest


#: Not under frontend/public: served only by the superadmin route api/presence_character.py.
PRIVATE_DIR = ROOT / ".cache" / "hopefx-presence"


def install_private(src: Path, *, dest_dir: Path = PRIVATE_DIR, expected_sha256: str | None = None) -> Path:
    """Install the owner's own Mixamo-derived character (owner decision 2026-12-01).

    Copies a local .glb the owner provides into the gitignored private folder and
    writes ``character.json`` with its sha256, which the frontend checks before
    drawing it. Nothing is downloaded. ``expected_sha256`` lets the owner pin the
    bytes they reviewed; without it the pin is taken from the file as installed.
    """
    body = Path(src).read_bytes()
    if body[:4] != b"glTF":
        raise ValueError(f"{src} is not a binary glTF (.glb) file")
    digest = hashlib.sha256(body).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise PinMismatch(f"{src}: sha256={digest}, expected {expected_sha256}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / "character.glb"
    tmp = out.with_suffix(".glb.part")
    tmp.write_bytes(body)
    tmp.replace(out)
    manifest = {
        "file": out.name,
        "sha256": digest,
        "name": Path(src).stem,
        "size": len(body),
        "source": "owner-provided local file (Mixamo-derived; personal superadmin use only)",
    }
    (dest_dir / "character.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse
    import os

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private", help="install the owner's local .glb (default: $PRESENCE_CHARACTER_PATH)")
    ap.add_argument("--sha256", help="expected sha256 of the private file")
    args = ap.parse_args([] if argv is None and __name__ != "__main__" else argv)
    private = args.private or os.environ.get("PRESENCE_CHARACTER_PATH")
    if private:
        try:
            out = install_private(Path(private), expected_sha256=args.sha256)
        except Exception as exc:
            print(f"FAIL private character: {exc}")
            return 1
        print(f"ok   private character -> {out}")
        return 0
    try:
        path = fetch()
    except Exception as exc:
        print(f"FAIL {ROSE.name}: {exc}")
        return 1
    print(f"ok   {ROSE.name}  sha256={ROSE.sha256[:16]}…  licence={ROSE.licence}  -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
