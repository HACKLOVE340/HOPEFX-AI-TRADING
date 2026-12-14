"""The WGC feed must not stop the data layer when its cache directory cannot be made.

Stack smoke test on 7ca3c63f (PR 453): the app runs on a read-only root, and
``WGCFeed.__init__`` called ``mkdir`` on ``data/wgc_cache``. EROFS propagated,
the data-layer orchestrator failed three start attempts, and trading was
blocked. The cache is the feed's last-resort layer and every cache write is
already best-effort, so an unwritable directory must cost the cache, not the
data layer. Other errors still raise.
"""

from __future__ import annotations

import errno
import logging
from pathlib import Path

import pytest

from data_layer.feeds.macro import wgc


def _refuse_mkdir(code: int):
    def _mkdir(self: Path, *args: object, **kwargs: object) -> None:
        raise OSError(code, "refused", str(self))

    return _mkdir


@pytest.mark.parametrize("code", [errno.EROFS, errno.EACCES, errno.EPERM])
def test_an_unwritable_cache_dir_does_not_stop_the_feed(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, code: int
) -> None:
    monkeypatch.setattr(Path, "mkdir", _refuse_mkdir(code))
    with caplog.at_level(logging.WARNING, logger=wgc.__name__):
        feed = wgc.WGCFeed()
    assert isinstance(feed, wgc.WGCFeed)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("not writable" in r.getMessage() for r in warnings), [r.getMessage() for r in warnings]


def test_any_other_mkdir_error_still_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "mkdir", _refuse_mkdir(errno.ENOSPC))
    with pytest.raises(OSError) as info:
        wgc.WGCFeed()
    assert info.value.errno == errno.ENOSPC


def test_a_writable_cache_dir_is_created(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / "wgc_cache"
    monkeypatch.setattr(wgc, "_CACHE_DIR", target)
    wgc.WGCFeed()
    assert target.is_dir()
