"""fix.cfg's DataDictionary must point at a file that exists in the repository.

QuickFIX resolves ``DataDictionary`` relative to the process working directory
(the repo root, where start.sh and the API run). A dangling path makes
``UseDataDictionary=Y`` fail at session start, so this test pins the path to the
vendored FIX 4.4 spec under ``execution/fix_spec/``.
"""

from __future__ import annotations

import configparser
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FIX_CFG = REPO / "fix.cfg"


def _session_cfg() -> configparser.ConfigParser:
    # fix.cfg is INI-style with [DEFAULT]/[SESSION] sections (no value interpolation).
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(FIX_CFG.read_text(encoding="utf-8"))
    return parser


def test_fix_cfg_exists() -> None:
    assert FIX_CFG.is_file()


def test_data_dictionary_points_at_a_tracked_file() -> None:
    cfg = _session_cfg()
    default = cfg["DEFAULT"] if cfg.has_section("DEFAULT") else {}
    use = str(default.get("UseDataDictionary", "N")).strip().upper()
    if use != "Y":
        pytest.skip("UseDataDictionary is not Y; no dictionary is required")
    path = str(default.get("DataDictionary", "")).strip()
    assert path, "UseDataDictionary=Y but DataDictionary is empty"
    resolved = REPO / path
    assert resolved.is_file(), f"DataDictionary {path!r} does not exist under {REPO}"


def test_vendored_fix44_dictionary_loads_with_quickfix() -> None:
    quickfix = pytest.importorskip("quickfix")
    dd = quickfix.DataDictionary(str(REPO / "execution" / "fix_spec" / "FIX44.xml"))
    assert dd.getVersion() == "FIX.4.4"
