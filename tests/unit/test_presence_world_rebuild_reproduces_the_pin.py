"""The owner's presence page can be rebuilt from the committed sources, byte for byte.

``docs/ai/prototypes/presence-world/tools/rebuild_page.py`` runs the prototype's
own build (``build.py`` then ``mkart.py``) with the template and script from
``source/proto`` and the private inputs taken from the pinned page. With the
sources unchanged it must reproduce the pin exactly; that is what makes a new
pinned version an honest diff on top of the owner's page.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORLD = ROOT / "docs" / "ai" / "prototypes" / "presence-world"
PARTS = WORLD / "built" / "rebuild-2026-11-27-camera-removed"
NAME = "presence-world-page-2026-11-27-camera-removed.html"
PIN = "e8a5b38680b464216c85b4fe4cffd2bd94789a6602e0472bf188477e03857b91"  # pragma: allowlist secret


def _tool():
    spec = importlib.util.spec_from_file_location("rebuild_page", WORLD / "tools" / "rebuild_page.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _pinned() -> str:
    archive = b"".join(p.read_bytes() for p in sorted(PARTS.glob(NAME.removesuffix(".html") + ".tgz.part*")))
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        handle = tar.extractfile(NAME)
        assert handle is not None
        return handle.read().decode("utf-8")


def test_unchanged_sources_rebuild_the_pinned_page_exactly() -> None:
    tool = _tool()
    pinned = _pinned()
    assert hashlib.sha256(pinned.encode()).hexdigest() == PIN
    picture, data = tool.private_inputs(pinned)
    src_dir = WORLD / "source" / "proto"
    out = tool.mkart(
        tool.build(
            (src_dir / "proto.src.html").read_text(encoding="utf-8"),
            (src_dir / "proto.script.js").read_text(encoding="utf-8"),
            picture,
            data,
        )
    )
    assert hashlib.sha256(out.encode()).hexdigest() == PIN


V2_PIN = "3a36efdc2f7920ff3c3322d8378da999460b022385c428a83de7773994554429"  # pragma: allowlist secret


def test_v2_is_the_owners_source_plus_the_overlay_only() -> None:
    """v2 = unchanged source/proto + source/overlay-v2 (seams matched once, one appended module)."""
    tool = _tool()
    picture, data = tool.private_inputs(_pinned())
    src_dir = WORLD / "source" / "proto"
    files = {n: (src_dir / n).read_text(encoding="utf-8") for n in ("proto.src.html", "proto.script.js")}
    files = tool.apply_overlay(files, WORLD / "source" / "overlay-v2")
    assert files["proto.script.js"].startswith((src_dir / "proto.script.js").read_text(encoding="utf-8"))
    out = tool.mkart(tool.build(files["proto.src.html"], files["proto.script.js"], picture, data))
    assert hashlib.sha256(out.encode()).hexdigest() == V2_PIN


V3_PIN = "6103da015c614bb144da9bd28b105d0d3e37d805c1692f0d3a8b714a9d8ab8c9"  # pragma: allowlist secret


def test_v3_is_v2_plus_only_the_natural_earth_land_block() -> None:
    """v3 = v2 with the land-data block regenerated from the pinned Natural Earth 1:110m land (fetched, not committed)."""
    import pytest

    tool = _tool()
    cache = tool.model_cache() / "yuiseki__natural-earth" / "ne_110m_land.parquet"
    if not cache.exists():
        pytest.skip("the pinned Natural Earth file is not in the model cache here")
    pinned = _pinned()
    picture, data = tool.private_inputs(pinned)
    src_dir = WORLD / "source" / "proto"
    files = {n: (src_dir / n).read_text(encoding="utf-8") for n in ("proto.src.html", "proto.script.js")}
    for name in ("overlay-v2", "overlay-v3"):
        overlay = WORLD / "source" / name
        files = tool.apply_overlay(files, overlay)
        spec = __import__("json").loads((overlay / "seams.json").read_text(encoding="utf-8"))
        if spec.get("data"):
            data = tool.apply_data(data, spec["data"], tool.model_cache())
    out = tool.mkart(tool.build(files["proto.src.html"], files["proto.script.js"], picture, data))
    assert hashlib.sha256(out.encode()).hexdigest() == V3_PIN
