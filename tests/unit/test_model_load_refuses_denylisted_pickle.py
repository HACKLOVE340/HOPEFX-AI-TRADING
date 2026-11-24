"""A model artifact whose pickle names a denylisted callable is refused at LOAD time.

Owner decision (2026-11-24): enforce the supply-chain pickle scanner when a
model is loaded, fail-closed, but refuse ONLY on an actual denylisted callable
found in the opcode stream -- never because a file is "partly scannable".
Joblib files with embedded raw arrays stop `pickletools` part-way; 21 of the 44
committed artifacts are like that and must keep loading exactly as before.

Gating mirrors the branch of `ml._verify_checksum` this is analogous to: a
checksum MISMATCH refuses in every environment and every directory (it does not
consult `_bootstrap_allowed`, which only governs a MISSING baseline). A
denylisted callable is a finding about the file's content, like a mismatch, so
it is refused everywhere too. The matrix test below pins that.

The denylisted payload used here is `os.getcwd` -- harmless if it ever ran --
and the tests assert `joblib.load` / `pickle.load` are never reached.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import pickle
from pathlib import Path

import pytest

import ml

REPO = Path(__file__).resolve().parents[2]


class _Evil:
    """Pickles to a REDUCE of `os.getcwd` (recorded as `posix.getcwd` on Linux) -- denylisted."""

    def __reduce__(self):
        return (os.getcwd, ())


def _write_baseline(directory: Path) -> None:
    """Record a correct sha256 baseline so `_verify_checksum` passes."""
    entries = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in directory.iterdir()
        if p.is_file() and p.suffix in {".pkl", ".joblib"}
    }
    ml._checksum_file_for(directory).write_text(json.dumps(entries, indent=2) + "\n")


@pytest.fixture
def never_deserialise(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record (and refuse) any attempt to unpickle during the test."""
    calls: list[str] = []
    import joblib

    def _jl(*_a, **_k):
        calls.append("joblib.load")
        raise AssertionError("joblib.load must not be reached for a refused artifact")

    def _pk(*_a, **_k):
        calls.append("pickle.load")
        raise AssertionError("pickle.load must not be reached for a refused artifact")

    monkeypatch.setattr(joblib, "load", _jl)
    monkeypatch.setattr(pickle, "load", _pk)
    return calls


def _raw_evil(directory: Path) -> Path:
    p = directory / "evil.pkl"
    p.write_bytes(pickle.dumps({"model": _Evil()}))
    return p


def _joblib_evil_before_array(directory: Path, compress: int = 0) -> Path:
    np = pytest.importorskip("numpy")
    joblib = pytest.importorskip("joblib")
    p = directory / f"evil_c{compress}.joblib"
    joblib.dump([_Evil(), np.arange(4096, dtype="float64")], p, compress=compress)
    return p


# ── refusal ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("app_env", ["production", "development", "test"])
@pytest.mark.parametrize("packaged", [True, False], ids=["packaged-dir", "other-dir"])
def test_a_denylisted_callable_is_refused_in_every_environment_and_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, never_deserialise: list[str], app_env: str, packaged: bool
) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    if packaged:
        monkeypatch.setattr(ml, "_PACKAGED", tmp_path)
    path = _raw_evil(tmp_path)
    _write_baseline(tmp_path)
    assert ml._verify_checksum(path) is True, "precondition: the sha256 check passes"

    result = ml.load_artifact(path)

    assert result.status == "refused"
    assert result.value is None
    assert "getcwd" in result.reason
    assert never_deserialise == []
    assert ml._try_load(path) is None


@pytest.mark.parametrize("compress", [0, 3], ids=["joblib-raw", "joblib-zlib"])
def test_a_joblib_dump_with_a_denylisted_callable_ahead_of_a_raw_array_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, never_deserialise: list[str], compress: int
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    path = _joblib_evil_before_array(tmp_path, compress)
    _write_baseline(tmp_path)

    result = ml.load_artifact(path)

    assert result.status == "refused", result.reason
    assert never_deserialise == []


def test_a_refusal_is_logged_critical(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    path = _raw_evil(tmp_path)
    _write_baseline(tmp_path)
    with caplog.at_level(logging.CRITICAL):
        assert ml.load_artifact(path).status == "refused"
    assert any(r.levelno == logging.CRITICAL and "getcwd" in r.getMessage() for r in caplog.records)


def test_a_dangerous_finding_still_refuses_when_the_file_is_also_partly_scannable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, never_deserialise: list[str]
) -> None:
    """Dangerous + unparseable in one file: the dangerous finding decides."""
    from core.pickle_scan import scan_pickle_file

    path = _joblib_evil_before_array(tmp_path)
    scan = scan_pickle_file(path)
    assert scan.dangerous, "precondition: the payload is seen"
    assert any(f.severity == "unparseable" for f in scan.findings), "precondition: also partly scannable"
    _write_baseline(tmp_path)
    monkeypatch.setenv("APP_ENV", "production")

    assert ml.load_artifact(path).status == "refused"


def test_the_checksum_check_still_runs_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A sha256 mismatch keeps its own refusal; the scan does not replace it."""
    monkeypatch.setenv("APP_ENV", "production")
    path = tmp_path / "ok.pkl"
    path.write_bytes(pickle.dumps({"a": 1}))
    ml._checksum_file_for(tmp_path).write_text(json.dumps({"ok.pkl": "0" * 64}))
    result = ml.load_artifact(path)
    assert result.status == "refused"
    assert "integrity check" in result.reason


# ── non-regression: partly scannable is NOT a refusal ────────────────────────


def test_a_real_partly_scannable_committed_artifact_still_loads_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """`rf_xauusd.pkl` is in the committed packaged baseline and stops pickletools part-way."""
    from core.pickle_scan import scan_pickle_file

    path = REPO / "ml" / "saved_models" / "rf_xauusd.pkl"
    scan = scan_pickle_file(path)
    assert any(f.severity == "unparseable" for f in scan.findings), "precondition: partly scannable"
    assert scan.dangerous == [], "precondition: no denylisted callable"
    assert not scan.clean, "precondition: a `.clean` rule WOULD refuse it"

    monkeypatch.setenv("APP_ENV", "production")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    result = ml.load_artifact(path)

    assert result.status == "loaded", result.reason
    assert result.value is not None
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_a_synthetic_partly_scannable_joblib_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    np = pytest.importorskip("numpy")
    joblib = pytest.importorskip("joblib")
    from core.pickle_scan import scan_pickle_file

    path = tmp_path / "arrays.joblib"
    joblib.dump({"w": np.arange(4096, dtype="float64"), "b": 1.5}, path)
    scan = scan_pickle_file(path)
    assert any(f.severity == "unparseable" for f in scan.findings) and not scan.dangerous
    _write_baseline(tmp_path)
    monkeypatch.setenv("APP_ENV", "production")

    result = ml.load_artifact(path)

    assert result.status == "loaded", result.reason
    assert float(result.value["b"]) == 1.5


def test_an_unresolved_stack_global_alone_is_not_a_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only `dangerous` refuses; `unresolved` is reported by the scanner, not acted on here."""
    from core.pickle_scan import Finding, ScanResult

    path = tmp_path / "ok.pkl"
    path.write_bytes(pickle.dumps({"a": 1}))
    _write_baseline(tmp_path)
    fake = ScanResult(path=str(path), findings=[Finding("unresolved", "STACK_GLOBAL", "?", "?", 0)])
    monkeypatch.setattr("core.pickle_scan.scan_pickle_file", lambda _p: fake)
    monkeypatch.setenv("APP_ENV", "production")

    assert ml.load_artifact(path).status == "loaded"


@pytest.mark.parametrize("app_env", ["production", "development", "test"])
@pytest.mark.parametrize("packaged", [True, False], ids=["packaged-dir", "other-dir"])
def test_a_scanner_failure_refuses_the_load_in_every_environment_and_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, never_deserialise: list[str], caplog, app_env: str, packaged: bool
) -> None:
    """Owner decision 2026-11-24: if the scanner ITSELF raises, the load is refused (fail closed)."""
    monkeypatch.setenv("APP_ENV", app_env)
    if packaged:
        monkeypatch.setattr(ml, "_PACKAGED", tmp_path)
    path = tmp_path / "ok.pkl"
    path.write_bytes(pickle.dumps({"a": 1}))
    _write_baseline(tmp_path)
    assert ml._verify_checksum(path) is True, "precondition: the sha256 check passes"

    def _boom(_p):
        raise RuntimeError("scanner exploded")

    monkeypatch.setattr("core.pickle_scan.scan_pickle_file", _boom)
    with caplog.at_level(logging.CRITICAL):
        result = ml.load_artifact(path)

    assert result.status == "refused", result.reason
    assert result.value is None
    assert "could not be scanned" in result.reason
    assert never_deserialise == []
    assert ml._try_load(path) is None
    assert any(r.levelno == logging.CRITICAL and "scanner exploded" in r.getMessage() for r in caplog.records)


def test_a_scanner_failure_on_one_file_does_not_break_loading_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    bad = tmp_path / "bad.pkl"
    good = tmp_path / "good.pkl"
    bad.write_bytes(pickle.dumps({"a": 1}))
    good.write_bytes(pickle.dumps({"a": 2}))
    _write_baseline(tmp_path)
    import core.pickle_scan as cp

    real = cp.scan_pickle_file

    def _flaky(p):
        if Path(p).name == "bad.pkl":
            raise RuntimeError("scanner exploded")
        return real(p)

    monkeypatch.setattr("core.pickle_scan.scan_pickle_file", _flaky)

    assert ml.load_artifact(bad).status == "refused"
    ok = ml.load_artifact(good)
    assert ok.status == "loaded", ok.reason
    assert ok.value == {"a": 2}
    assert ml.load_artifact(bad).status == "refused", "and the failure is not remembered as a pass"


@pytest.mark.parametrize(
    "payload",
    [pickle.dumps({"a": [1, 2, 3]})[:-4], b"\x00\xffgarbage", b""],
    ids=["truncated", "junk", "empty"],
)
def test_a_malformed_pickle_is_reported_unparseable_not_a_scanner_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: bytes
) -> None:
    """The scanner does not raise on malformed bytes; it reports `unparseable`, which is not a refusal.

    The load then proceeds to the deserialiser, which is what fails (status `unreadable`), exactly as before.
    """
    from core.pickle_scan import scan_pickle_file

    path = tmp_path / "bad.pkl"
    path.write_bytes(payload)
    scan = scan_pickle_file(path)  # must not raise
    assert any(f.severity == "unparseable" for f in scan.findings) and not scan.dangerous
    _write_baseline(tmp_path)
    monkeypatch.setenv("APP_ENV", "production")

    result = ml.load_artifact(path)

    assert "could not be scanned" not in result.reason


def test_no_committed_artifact_carries_a_denylisted_callable() -> None:
    """Sweep: the load-time scan refuses none of the 44 committed artifacts (scan only, no load)."""
    paths = [
        p
        for root in (REPO / "ml" / "saved_models", REPO / "ml" / "rl_models")
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.suffix in {".pkl", ".pickle", ".joblib"}
    ]
    assert len(paths) >= 40, "precondition: the committed artifacts were found"
    refused = {str(p.relative_to(REPO)): found for p in paths if (found := ml._denylisted_callables(p))}
    assert refused == {}


def test_ai_supply_chain_reexports_the_one_scanner() -> None:
    """One denylist: the report-only path and the load-time path use the same code."""
    import ai.supply_chain as sc
    import core.pickle_scan as cp

    assert sc.scan_pickle_file is cp.scan_pickle_file
    assert sc.scan_directory is cp.scan_directory
    from ai.supply_chain import pickle_scan as legacy

    assert legacy.DANGEROUS_MODULES is cp.DANGEROUS_MODULES
