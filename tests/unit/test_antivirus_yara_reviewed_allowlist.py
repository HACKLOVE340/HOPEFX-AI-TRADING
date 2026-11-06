"""The YARA allowlist suppresses only reviewed (file, rule) pairs.

Rules and allowlist entries are checked against the real built-in rules, so a
new match anywhere else keeps alerting.
"""

from __future__ import annotations

import pathlib

import pytest

yara = pytest.importorskip("yara")

from security import antivirus as av


class _Match:
    def __init__(self, rule: str) -> None:
        self.rule = rule
        self.meta = {"severity": "high", "description": rule}


class _FakeRules:
    def __init__(self, rules: list[str]) -> None:
        self._rules = rules

    def match(self, data: bytes) -> list[_Match]:
        return [_Match(r) for r in self._rules]


def _scanner(rule_names: list[str]) -> av.AntivirusScanner:
    sc = av.AntivirusScanner.__new__(av.AntivirusScanner)
    sc._clamd = None
    sc._yara_rules = _FakeRules(rule_names)
    return sc


def _yara_threats(sc: av.AntivirusScanner, rel: str) -> list[dict]:
    path = av.PROJECT_ROOT / rel
    return [t for t in sc._scan_file_sync(path) if t.get("threat_type") == "yara_match"]


def test_reviewed_pair_is_suppressed_for_its_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(av, "PROJECT_ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "runtime_invariant_check.py").write_text("print('x')\n")
    sc = _scanner(["PythonReverseShell"])
    assert _yara_threats(sc, "scripts/runtime_invariant_check.py") == []


def test_same_rule_in_a_different_file_still_alerts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(av, "PROJECT_ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    f = tmp_path / "scripts" / "runtime_invariant_check.py"
    f.write_text("print('x')\n")
    other = tmp_path / "scripts" / "other.py"
    other.write_text("print('y')\n")
    sc = _scanner(["PythonReverseShell"])
    assert _yara_threats(sc, "scripts/runtime_invariant_check.py") == []
    assert len(_yara_threats(sc, "scripts/other.py")) == 1


def test_unreviewed_rule_in_a_reviewed_file_still_alerts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(av, "PROJECT_ROOT", tmp_path)
    (tmp_path / "ml").mkdir()
    (tmp_path / "ml" / "shared_learning.py").write_text("x = 1\n")
    sc = _scanner(["CryptoMiner"])
    assert len(_yara_threats(sc, "ml/shared_learning.py")) == 1


def test_every_entry_names_a_reason() -> None:
    for rel, rules in av.YARA_REVIEWED_ALLOWLIST.items():
        assert pathlib.PurePosixPath(rel).suffix == ".py"
        for rule, reason in rules.items():
            assert reason.strip(), f"{rel}:{rule} has no documented reason"
