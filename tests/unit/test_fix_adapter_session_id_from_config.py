# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The quickfix initiator's session ID comes from configuration, not iteration.

Regression: execution/fix_adapter.py iterated ``SocketInitiator.getSessions()``.
In quickfix 1.15.x that returns an opaque SWIG pointer with no Python iterator,
so ``start()`` raised ``TypeError: 'SwigPyObject' object is not iterable`` and
the session ID was never set. The adapter now builds the SessionID from the
configured BeginString / SenderCompID / TargetCompID.
"""

import pytest

quickfix = pytest.importorskip("quickfix")

from execution.fix_adapter import FIXAdapter

SETTINGS = """[DEFAULT]
ConnectionType=initiator
HeartBtInt=30
FileStorePath=fix_store
FileLogPath=fix_log
StartTime=00:00:00
EndTime=00:00:00
UseDataDictionary=N

[SESSION]
BeginString=FIX.4.4
SenderCompID=HOPEFXTEST
TargetCompID=BROKERTEST
SocketConnectHost=127.0.0.1
SocketConnectPort=1
"""


def test_session_id_is_read_from_settings_file(tmp_path):
    cfg = tmp_path / "fix.cfg"
    cfg.write_text(SETTINGS)
    adapter = FIXAdapter(config_file=str(cfg))
    sid = adapter._configured_session_id()
    assert sid.getBeginString().getValue() == "FIX.4.4"
    assert sid.getSenderCompID().getValue() == "HOPEFXTEST"
    assert sid.getTargetCompID().getValue() == "BROKERTEST"


def test_session_id_falls_back_to_adapter_ids_without_a_file(tmp_path):
    adapter = FIXAdapter(config_file=str(tmp_path / "missing.cfg"))
    sid = adapter._configured_session_id()
    assert sid.getSenderCompID().getValue() == adapter.sender_comp_id
    assert sid.getTargetCompID().getValue() == adapter.target_comp_id


class _OpaqueSessions:
    """quickfix 1.15.x: getSessions() is a SWIG pointer, not iterable."""

    def getSessions(self):
        raise TypeError("'SwigPyObject' object is not iterable")


class _ListSessions:
    def __init__(self, sids):
        self._sids = sids

    def getSessions(self):
        return self._sids


def test_opaque_session_list_falls_back_to_configured_session(tmp_path):
    cfg = tmp_path / "fix.cfg"
    cfg.write_text(SETTINGS)
    adapter = FIXAdapter(config_file=str(cfg))
    adapter._initiator = _OpaqueSessions()
    sid = adapter._first_session_id()
    assert sid.getSenderCompID().getValue() == "HOPEFXTEST"
    assert sid.getTargetCompID().getValue() == "BROKERTEST"


def test_iterable_session_list_uses_its_first_entry(tmp_path):
    adapter = FIXAdapter(config_file=str(tmp_path / "missing.cfg"))
    adapter._initiator = _ListSessions(["SESSION-1", "SESSION-2"])
    assert adapter._first_session_id() == "SESSION-1"


def test_no_sessions_leaves_the_session_id_unset(tmp_path):
    adapter = FIXAdapter(config_file=str(tmp_path / "missing.cfg"))
    adapter._initiator = _ListSessions([])
    assert adapter._first_session_id() is None


def test_quickfix_config_error_becomes_runtime_error(tmp_path):
    """A rejected quickfix config must surface as RuntimeError so FIXRouter falls back.

    FIXRouter._init_fix catches (ImportError, OSError, ValueError, RuntimeError).
    quickfix.ConfigError is none of those, so it used to escape the router.
    """
    cfg = tmp_path / "fix_bad_dict.cfg"
    cfg.write_text(
        SETTINGS.replace(
            "UseDataDictionary=N\n",
            "UseDataDictionary=Y\nDataDictionary=/nonexistent/path/FIX44.xml\n",
        )
    )
    adapter = FIXAdapter(config_file=str(cfg))
    with pytest.raises(RuntimeError, match="rejected by quickfix"):
        adapter.start()
