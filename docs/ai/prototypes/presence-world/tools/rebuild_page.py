"""Rebuild the presence world page from the committed sources, reproducibly.

The prototype's own build is ``build.py`` (template + script + picture + data
blocks) followed by ``FINAL=1 mkart.py`` (ASCII-escape, strip the document
wrapper); both are in ``presence-world-tools-py-2026-11-13.tar.gz``. Their
private inputs (the owner's picture, the Mixamo-derived ``*.b64`` models, the
roster and skills blocks) are not in the repository, but every one of them is
embedded verbatim in the pinned page. This script runs the same two steps with
the template and script from a source folder and the private inputs taken from
the pinned page, so:

* with ``source/proto`` unchanged it reproduces the pinned page byte for byte
  (sha256 e8a5b386...57b91), which proves the pipeline is faithful;
* with an edited ``proto.script.js`` it produces the next version, which then
  gets its own pin.

    python -I rebuild_page.py --pinned <old.html> --source <proto dir> --out <new.html>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ASCII_END = 128
BMP_END = 0x10000
PUBLISH_IMPORTMAP = (
    '{"imports":{"three":"https://unpkg.com/three@0.186.1/build/three.module.js",'
    '"three/addons/":"https://unpkg.com/three@0.186.1/examples/jsm/"}}'
)


def private_inputs(pinned: str) -> tuple[str, str]:
    """(picture data URI, the data blocks as build.py writes them)."""
    pics = set(re.findall(r"data:image/webp;base64,[A-Za-z0-9+/=]+", pinned))
    if len(pics) != 1:
        raise SystemExit(f"expected one picture in the pinned page, found {len(pics)}")
    blocks = re.findall(r'<script type="text/plain" id="[a-z0-9-]+">.*?</script>', pinned, re.S)
    return pics.pop(), "".join(b + "\n" for b in blocks)


def build(src: str, script: str, picture: str, data: str) -> str:
    """build.py's render() for the publish import map."""
    h = src.replace("__IMPORTMAP__", PUBLISH_IMPORTMAP).replace("__PICTURE__", picture).replace("__SCRIPT__", script)
    return h.replace("</body>", data + "</body>")


def mkart(h: str) -> str:
    """mkart.py, verbatim in behaviour."""
    title = re.search(r"<title>(.*?)</title>", h, re.S).group(0)
    style = re.search(r"<style>.*?</style>", h, re.S).group(0)
    if "color-scheme:dark" not in style:
        style = style.replace(":root{", ":root{color-scheme:dark;", 1)
    imap = re.search(r'<script type="importmap">.*?</script>', h, re.S).group(0)
    body = re.search(r"<body>(.*)</body>", h, re.S).group(1)
    out = '<meta charset="utf-8">\n' + title + "\n" + style + "\n" + imap + "\n" + body

    def esc_js(t: str) -> str:
        res = []
        for c in t:
            o = ord(c)
            if o < ASCII_END:
                res.append(c)
            elif o < BMP_END:
                res.append(f"\\u{o:04x}")
            else:
                hi, lo = 0xD800 + ((o - BMP_END) >> 10), 0xDC00 + ((o - BMP_END) & 0x3FF)
                res.append(f"\\u{hi:04x}\\u{lo:04x}")
        return "".join(res)

    def esc_html(t: str) -> str:
        return "".join(c if ord(c) < ASCII_END else f"&#{ord(c)};" for c in t)

    parts = re.split(r"(<script\b[^>]*>.*?</script>)", out, flags=re.S)
    out = "".join(esc_js(p) if p.startswith("<script") else esc_html(p) for p in parts)
    assert all(ord(c) < ASCII_END for c in out)
    assert "<!doctype" not in out.lower() and "<head" not in out and "<body" not in out
    return out


def apply_overlay(files: dict[str, str], overlay: Path) -> dict[str, str]:
    """Apply ``seams.json``: each find must occur exactly once; then append modules."""
    spec = json.loads((overlay / "seams.json").read_text(encoding="utf-8"))
    out = dict(files)
    for seam in spec["seams"]:
        text = out[seam["file"]]
        count = text.count(seam["find"])
        if count != 1:
            raise SystemExit(f"seam in {seam['file']} matched {count} times, expected 1: {seam['find'][:60]!r}")
        out[seam["file"]] = text.replace(seam["find"], seam["replace"])
    for target, modules in spec.get("append", {}).items():
        for name in modules:
            out[target] = out[target] + (overlay / name).read_text(encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pinned", required=True, type=Path)
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--overlay", type=Path, help="a folder with seams.json and appended modules (a new version)")
    a = ap.parse_args()
    picture, data = private_inputs(a.pinned.read_text(encoding="utf-8"))
    files = {name: (a.source / name).read_text(encoding="utf-8") for name in ("proto.src.html", "proto.script.js")}
    if a.overlay:
        files = apply_overlay(files, a.overlay)
    out = mkart(build(files["proto.src.html"], files["proto.script.js"], picture, data))
    a.out.write_text(out, encoding="utf-8")
    print(a.out.name, len(out.encode()), hashlib.sha256(out.encode()).hexdigest())


if __name__ == "__main__":
    main()
