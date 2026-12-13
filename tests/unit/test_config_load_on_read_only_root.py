"""The app's ``config`` component must start on a read-only root filesystem.

docker-compose runs the API with ``read_only: true``. ``ConfigManager.load_config``
wrote the default config to ``config/config.<env>.json`` when no file existed, so on
that root filesystem it raised EROFS, the REQUIRED ``config`` component failed and
startup aborted (stack smoke test on fadab696: readiness 503, login 503 "Auth service
not initialised"). Loading must not depend on being able to persist the defaults;
an explicit ``save_config`` still raises.
"""

from __future__ import annotations

import errno
import json
import logging
from pathlib import Path

import pytest

from config.config_manager import AppConfig, ConfigManager


def _refuse_writes(monkeypatch, err: int) -> None:
    real_open = Path.open

    def guarded(self, mode="r", *args, **kwargs):
        if "w" in mode or "a" in mode or "x" in mode:
            raise OSError(err, "simulated", str(self))
        return real_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)


@pytest.mark.parametrize("err", [errno.EROFS, errno.EACCES, errno.EPERM])
def test_load_config_uses_defaults_when_the_directory_cannot_be_written(tmp_path, monkeypatch, caplog, err):
    mgr = ConfigManager(config_dir=str(tmp_path))
    _refuse_writes(monkeypatch, err)
    with caplog.at_level(logging.WARNING, logger="config.config_manager"):
        cfg = mgr.load_config("production")
    assert isinstance(cfg, AppConfig)
    assert cfg.environment == "production"
    assert mgr.config is cfg
    assert mgr._config_hash is not None
    assert not (tmp_path / "config.production.json").exists()
    assert any("not persisted" in r.getMessage() for r in caplog.records)


def test_save_config_still_raises_on_a_read_only_directory(tmp_path, monkeypatch):
    mgr = ConfigManager(config_dir=str(tmp_path))
    _refuse_writes(monkeypatch, errno.EROFS)
    cfg = mgr.load_config("production")
    with pytest.raises(OSError):
        mgr.save_config(cfg)


def test_other_write_errors_still_propagate(tmp_path, monkeypatch):
    mgr = ConfigManager(config_dir=str(tmp_path))
    _refuse_writes(monkeypatch, errno.ENOSPC)
    with pytest.raises(OSError):
        mgr.load_config("production")


def test_a_writable_directory_still_gets_the_default_file(tmp_path):
    mgr = ConfigManager(config_dir=str(tmp_path))
    loaded = mgr.load_config("production")
    written = tmp_path / "config.production.json"
    data = json.loads(written.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and data, "the default file must hold the default config, not be empty"
    assert loaded is not None
