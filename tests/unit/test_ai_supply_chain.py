"""AI supply chain: signed manifests, SBOM, and the static pickle scanner."""

from __future__ import annotations

import json
import os
import pickle
import zlib
from pathlib import Path

import pytest

from ai.supply_chain import (
    Manifest,
    ManifestError,
    SigningKeyMissing,
    build_manifest,
    generate_sbom,
    scan_directory,
    scan_pickle_bytes,
    scan_pickle_file,
    verify_manifest,
)

KEY = "k" * 32
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def art(tmp_path: Path) -> Path:
    (tmp_path / "m.bin").write_bytes(b"model-bytes")
    (tmp_path / "d.csv").write_bytes(b"a,b\n1,2\n")
    return tmp_path


def _manifest(art: Path) -> Manifest:
    return build_manifest(art, ["m.bin", "d.csv"], source="vendor", licence="MIT", created_by="hope", key=KEY)


# --- manifests -------------------------------------------------------------------


def test_round_trip_verifies(art):
    m = Manifest.from_json(_manifest(art).to_json())
    assert verify_manifest(m, art, key=KEY).ok


def test_signing_refused_without_key(art, monkeypatch):
    monkeypatch.delenv("AI_ARTIFACT_SIGNING_KEY", raising=False)
    with pytest.raises(SigningKeyMissing):
        build_manifest(art, ["m.bin"], source="s", licence="MIT", created_by="h")
    with pytest.raises(SigningKeyMissing):
        build_manifest(art, ["m.bin"], source="s", licence="MIT", created_by="h", key="short")


def test_key_from_environment(art, monkeypatch):
    monkeypatch.setenv("AI_ARTIFACT_SIGNING_KEY", KEY)
    m = build_manifest(art, ["m.bin"], source="s", licence="MIT", created_by="h")
    assert verify_manifest(m, art).ok


def test_tampered_file_detected(art):
    m = _manifest(art)
    (art / "m.bin").write_bytes(b"model-bytez")  # same size, different content
    r = verify_manifest(m, art, key=KEY)
    assert not r.ok and r.tampered == ["m.bin"] and r.signature_valid


def test_size_change_and_missing_file_detected(art):
    m = _manifest(art)
    (art / "m.bin").write_bytes(b"longer than before")
    (art / "d.csv").unlink()
    r = verify_manifest(m, art, key=KEY)
    assert r.size_mismatch == ["m.bin"] and r.tampered == ["m.bin"] and r.missing == ["d.csv"] and not r.ok


def test_edited_metadata_breaks_signature(art):
    data = json.loads(_manifest(art).to_json())
    data["entries"][0]["licence"] = "Apache-2.0"
    r = verify_manifest(Manifest.from_json(json.dumps(data)), art, key=KEY)
    assert not r.signature_valid and not r.ok


def test_wrong_key_fails_signature(art):
    assert not verify_manifest(_manifest(art), art, key="z" * 32).signature_valid


def test_manifest_requires_provenance_fields_and_stays_inside_base(art):
    with pytest.raises(ManifestError):
        build_manifest(art, ["m.bin"], source="", licence="MIT", created_by="h", key=KEY)
    with pytest.raises(ManifestError):
        build_manifest(art, ["../outside"], source="s", licence="MIT", created_by="h", key=KEY)


# --- SBOM ------------------------------------------------------------------------


def test_sbom_shape_pins_and_ranges(tmp_path):
    f = tmp_path / "requirements.txt"
    f.write_text(
        "# c\nFastAPI==0.110.0\nnumpy>=1.26,<2 ; python_version>'3.9'\nSome_Pkg[extra]==1.0 \\\n"
        "    --hash=sha256:" + "a" * 64 + "\n-r other.txt\nbare\n",
        encoding="utf-8",
    )
    bom = generate_sbom([f])
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.5"
    by = {c["name"]: c for c in bom["components"]}
    assert by["fastapi"]["version"] == "0.110.0" and by["fastapi"]["purl"] == "pkg:pypi/fastapi@0.110.0"
    assert "version" not in by["numpy"]  # ranged: no invented version
    assert {"name": "hopefx:specifier", "value": ">=1.26,<2"} in by["numpy"]["properties"]
    assert by["some-pkg"]["hashes"] == [{"alg": "SHA-256", "content": "a" * 64}]
    assert "bare" in by


def test_sbom_over_the_real_requirements():
    bom = generate_sbom([REPO / "requirements.txt", REPO / "requirements.lock"])
    names = {c["name"] for c in bom["components"]}
    assert "fastapi" in names and len(bom["components"]) > 50
    json.dumps(bom)  # serialisable


# --- pickle scanner --------------------------------------------------------------


class _Evil:
    """Never unpickled: pickle.dumps only records the reduce tuple."""

    def __init__(self, fn, *args):
        self.fn, self.args = fn, args

    def __reduce__(self):
        return (self.fn, self.args)


def test_scanner_flags_os_system_without_executing(tmp_path):
    marker = tmp_path / "pwned"
    blob = pickle.dumps(_Evil(os.system, f"touch {marker}"), protocol=0)
    r = scan_pickle_bytes(blob)
    assert [f.module for f in r.dangerous] and r.dangerous[0].name == "system"
    assert not marker.exists()


@pytest.mark.parametrize("protocol", [0, 2, 4, 5])
def test_scanner_flags_eval_and_subprocess_across_protocols(protocol):
    import subprocess

    ev = scan_pickle_bytes(pickle.dumps(_Evil(eval, "1+1"), protocol=protocol))
    sp = scan_pickle_bytes(pickle.dumps(_Evil(subprocess.check_output, ["id"]), protocol=protocol))
    assert any(f.name == "eval" and f.module in {"builtins", "__builtin__"} for f in ev.dangerous)
    assert any(f.module in {"subprocess", "commands"} for f in sp.dangerous)  # protocol 0/1 renames it


def test_scanner_passes_benign_and_does_not_flag_safe_builtins():
    r = scan_pickle_bytes(pickle.dumps({"a": [1, 2, 3], "b": frozenset({1}), "c": bytearray(b"x")}, protocol=4))
    assert r.clean and not r.dangerous


def test_scanner_inflates_zlib_and_still_finds_the_payload():
    blob = zlib.compress(pickle.dumps(_Evil(os.system, "x"), protocol=2))
    r = scan_pickle_bytes(blob)
    assert r.inflated and r.dangerous


def test_garbage_is_unparseable_not_clean():
    r = scan_pickle_bytes(b"\xffnot a pickle at all")
    assert not r.clean and r.findings[0].severity == "unparseable"


def test_recorded_scan_of_the_committed_model_artifacts():
    """Honest record (2026-11-08), measured over ml/ -- artifacts are not modified.

    * No file references os/subprocess/sys/socket/builtins.eval etc.
    * Three joblib files (random_forest_model.pkl x2, rf_xauusd.pkl) embed raw numpy
      bytes between pickle segments, which pickletools cannot cross: they are
      PARTIALLY scanned (opcodes before the first raw array only) and reported as
      unparseable. Unmeasured is not clean, so they are named here.
    * Re-measured 2026-11-22: 701102f6c (2026-11-16) committed nine per-symbol
      directories, each with an `rf.pkl` and an `xgb.pkl`. All 18 have the same
      shape (raw arrays between segments), so they are partially scanned too and
      join the list; none references a denylisted callable. 42 files scanned.
    """
    results = scan_directory(REPO / "ml")
    assert len(results) >= 20  # the scan actually found the artifacts
    assert [r.path for r in results if r.dangerous] == []
    partial = sorted(Path(r.path).relative_to(REPO).as_posix() for r in results if not r.clean)
    per_symbol = [
        f"ml/saved_models/{symbol}/{name}.pkl"
        for symbol in (
            "AUD_USD",
            "BTC_USD",
            "EUR_USD",
            "GBP_USD",
            "NZD_USD",
            "USD_CAD",
            "USD_CHF",
            "USD_JPY",
            "XAG_USD",
        )
        for name in ("rf", "xgb")
    ]
    assert partial == sorted(
        per_symbol
        + [
            "ml/saved_models/GCF/random_forest_model.pkl",
            "ml/saved_models/XAU_USD/random_forest_model.pkl",
            "ml/saved_models/rf_xauusd.pkl",
        ]
    )
    for r in results:
        if not r.clean:
            assert r.stopped_at is not None and r.stopped_at < r.bytes_scanned
    assert scan_pickle_file(REPO / "ml/saved_models/xgb_macro_oos.pkl").clean
