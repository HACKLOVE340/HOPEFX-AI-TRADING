# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Data-layer caches must not stop startup when the container root is read-only.

Stack smoke test run 49380370134 on main (b968f95a): after PR #459 fixed
``data/wgc_cache``, the very next data-layer import (``data_layer/replay/dukascopy.py``)
called ``_CACHE_DIR.mkdir`` on ``data/dukascopy_cache`` at module import time via
``dukascopy_fetcher = DukascopyFetcher()``. ``EROFS`` propagated and knocked out
both ``orchestrator`` and ``price_engine`` in ``/api/health/ready``.

The three sibling macro feeds (``imf_gold.py``, ``cftc_cot.py``, ``yahoo_macro.py``)
carried the exact same unprotected ``_CACHE_DIR.mkdir`` at module import time.
All four caches are best-effort layers: an unwritable directory (``EROFS``,
``EACCES``, ``EPERM``) must cost the local cache only, never startup or import.
Other errors (such as ``ENOSPC``) must still raise.
"""

from __future__ import annotations

import errno
import importlib
import logging
from datetime import datetime, timezone
from pathlib import Path

import pytest

from data_layer.feeds.macro import cftc_cot, imf_gold, yahoo_macro
from data_layer.replay import dukascopy

pytestmark = pytest.mark.unit


def _refuse_mkdir(code: int):
    def _mkdir(self: Path, *args: object, **kwargs: object) -> None:
        raise OSError(code, "refused", str(self))

    return _mkdir


@pytest.mark.parametrize("code", [errno.EROFS, errno.EACCES, errno.EPERM])
def test_dukascopy_survives_unwritable_cache_dir_at_init_and_save(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    code: int,
) -> None:
    monkeypatch.setattr(Path, "mkdir", _refuse_mkdir(code))
    with caplog.at_level(logging.WARNING, logger=dukascopy.__name__):
        fetcher = dukascopy.DukascopyFetcher()
        # Saving to an unwritable cache must also degrade cleanly instead of crashing _fetch_hour.
        fetcher._save_cache("XAUUSD", datetime(2024, 1, 2, 12, tzinfo=timezone.utc), b"abc")
    assert isinstance(fetcher, dukascopy.DukascopyFetcher)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("not writable" in msg for msg in warnings), warnings


def test_dukascopy_other_mkdir_error_still_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "mkdir", _refuse_mkdir(errno.ENOSPC))
    with pytest.raises(OSError) as info:
        dukascopy.DukascopyFetcher()
    assert info.value.errno == errno.ENOSPC


def test_dukascopy_writable_cache_dir_is_created_and_written(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    target = tmp_path / "dukascopy_cache"
    monkeypatch.setattr(dukascopy, "_CACHE_DIR", target)
    fetcher = dukascopy.DukascopyFetcher()
    assert target.is_dir()
    hour = datetime(2024, 1, 2, 12, tzinfo=timezone.utc)
    fetcher._save_cache("XAUUSD", hour, b"bi5-bytes")
    assert fetcher._load_cache("XAUUSD", hour) == b"bi5-bytes"


@pytest.mark.parametrize(
    ("module", "cls_name"),
    [
        (imf_gold, "IMFGoldFeed"),
        (cftc_cot, "CFTCCOTFeed"),
        (yahoo_macro, "YahooMacroFeed"),
    ],
)
@pytest.mark.parametrize("code", [errno.EROFS, errno.EACCES, errno.EPERM])
def test_macro_feeds_survive_unwritable_cache_dir_on_import_and_init(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    module,
    cls_name: str,
    code: int,
) -> None:
    monkeypatch.setattr(Path, "mkdir", _refuse_mkdir(code))
    with caplog.at_level(logging.WARNING, logger=module.__name__):
        reloaded = importlib.reload(module)
        feed = getattr(reloaded, cls_name)()
    assert isinstance(feed, getattr(reloaded, cls_name))
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("not writable" in msg for msg in warnings), warnings


@pytest.mark.parametrize(
    ("module", "cls_name"),
    [
        (imf_gold, "IMFGoldFeed"),
        (cftc_cot, "CFTCCOTFeed"),
        (yahoo_macro, "YahooMacroFeed"),
    ],
)
def test_macro_feeds_other_mkdir_error_still_raises(
    monkeypatch: pytest.MonkeyPatch,
    module,
    cls_name: str,
) -> None:
    monkeypatch.setattr(Path, "mkdir", _refuse_mkdir(errno.ENOSPC))
    with pytest.raises(OSError) as info:
        getattr(module, cls_name)()
    assert info.value.errno == errno.ENOSPC
