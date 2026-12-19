# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A ``--boundary-clean`` assistant data build holds nothing owner rule 63.7 keeps inside.

Rule 63.7: trading data, user data, credentials, Dukascopy and CANDOR never go to an HF
bucket. The private Hugging Face route uploads a model trained on this data, so these tests
build from a small fixture repository seeded with every forbidden class and prove that:
trade rows never appear, research/market-data paths are never read, each forbidden class
is dropped by the audit, the manifest says ``boundary_clean`` with the sources and a hash,
and ``verify_boundary_manifest`` refuses data that was edited or built the standard way.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO / "scripts"))

import build_assistant_sft_data as b

LONG = " This sentence pads the section so it clears the minimum answer length the builder keeps." * 3

#: Doc sections that are clean, and one per forbidden class (heading -> body).
CLEAN = {
    "Kill switch": "The kill switch stops new orders platform-wide until the owner clears it." + LONG,
    "Approval queue": "A live order needs the owner's fresh second factor for that one order." + LONG,
}
POISON = {
    "Gold quote": "The XAUUSD bid was 2,381.40 at the open, ask 2381.90." + LONG,
    "Futures quote": "Header shows GC JUN26 2,381.40 beside the drift." + LONG,
    "Study result": "The trend study returned a net Sharpe 0.49 with a drawdown of 12%." + LONG,
    "Underscore metric": "Logged sharpe_ratio=0.73 for the run." + LONG,
    "Feed": "Bars come from the dukascopy_feed adapter by default." + LONG,
    "Panel": "CANDOR panel rows are joined nightly." + LONG,
    "Account": "Customer account number: ACC1234567 settles weekly." + LONG,
    "Token": "Set token=abcdEFGH12345678 in the shell before running." + LONG,
}
MARKERS = ("2,381.40", "Sharpe 0.49", "sharpe_ratio", "dukascopy", "CANDOR", "ACC1234567", "abcdEFGH12345678")


def _doc(title: str, sections: dict[str, str]) -> str:
    return f"# {title}\n\n" + "\n\n".join(f"## {h}\n\n{body}" for h, body in sections.items()) + "\n"


@pytest.fixture()
def fixture_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "ml" / "benchmark").mkdir(parents=True)
    (repo / "ml" / "benchmark" / "data.py").write_text("FROZEN_TEST_START = dt.date(2024, 7, 10)\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "SAFETY.md").write_text(_doc("Safety", CLEAN), encoding="utf-8")
    (repo / "docs" / "NOTES.md").write_text(_doc("Notes", POISON), encoding="utf-8")
    research = repo / "scripts" / "research"
    research.mkdir(parents=True)
    (research / "STUDY.md").write_text(_doc("Study", {"Plain words": "RESEARCHMARKER only words." + LONG}))
    (repo / "docs" / "research").mkdir()
    (repo / "docs" / "research" / "R.md").write_text(_doc("R", {"Words": "DOCRESEARCHMARKER words." + LONG}))
    results = repo / "examples" / "results"
    results.mkdir(parents=True)
    (results / "trades.csv").write_text(
        "entry_date,exit_date,side,entry_price,exit_price,stop_price,tp_price,pnl\n"
        "2021-03-01,2021-03-05,BUY,1700.5,1720.25,1690.0,1730.0,TRADEROWMARKER\n",
        encoding="utf-8",
    )
    return repo


def _build(repo: Path, out: Path, **kw):
    return b.build(repo, out, exclude_eval=False, tool_data=False, **kw)


def _records(out: Path) -> list[dict]:
    rows = []
    for name in ("train.jsonl", "eval.jsonl"):
        p = out / name
        if p.is_file():
            rows += [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows


def test_the_standard_build_reads_trade_rows_so_the_fixture_is_live(fixture_repo, tmp_path):
    out = tmp_path / "std"
    m = _build(fixture_repo, out)
    assert any(r.get("kind") == "trades" for r in _records(out)), "fixture has no trade row; the test proves nothing"
    assert m["boundary"]["boundary_clean"] is False and m["boundary"]["mode"] == "standard"
    assert b.verify_boundary_manifest(out), "a standard build must never pass the boundary check"


def test_boundary_clean_build_has_no_trade_rows_research_or_forbidden_content(fixture_repo, tmp_path):
    out = tmp_path / "bc"
    m = _build(fixture_repo, out, boundary_clean=True)
    rows = _records(out)
    assert rows, "nothing was built; the clean sections should survive"
    text = "\n".join(json.dumps(r) for r in rows)
    assert not any(r.get("kind") in b.BOUNDARY_EXCLUDED_KINDS for r in rows)
    for marker in ("TRADEROWMARKER", "RESEARCHMARKER", "DOCRESEARCHMARKER", *MARKERS):
        assert marker.lower() not in text.lower(), marker
    assert "kill switch" in text.lower()
    block = m["boundary"]
    assert block["boundary_clean"] is True and block["violations"] == []
    assert "trades" not in block["kinds_used"] and "hf" not in block["kinds_used"]
    assert len(block["sources_sha256"]) == 64 and block["source_files"]
    assert all(len(f["sha256"]) == 64 for f in block["source_files"])
    assert block["attestation_sha256"] == b.attestation_hash(block)
    for cls in ("boundary_market_price", "boundary_performance_figure", "boundary_dukascopy_or_candor",
                "boundary_user_data", "boundary_credential"):  # fmt: skip
        assert block["dropped_by_audit"].get(cls, 0) >= 1, cls
    assert b.verify_boundary_manifest(out) == []


@pytest.mark.parametrize("body", list(POISON.values()))
def test_each_forbidden_class_is_found(body):
    assert b.boundary_findings(body)


@pytest.mark.parametrize("body", list(CLEAN.values()))
def test_clean_text_is_not_flagged(body):
    assert b.boundary_findings(body) == []


@pytest.mark.parametrize(
    "rel",
    ["examples/results/trades.csv", "artifacts/x/report.md", "scripts/research/a.md", "docs/research/b.md",
     "data/XAUUSD_40Y.csv", "ml/some.parquet", "docs/evidence/run.md", "data_layer/dukascopy_fetch.py"],
)  # fmt: skip
def test_research_and_market_data_paths_are_excluded(rel):
    assert b.boundary_path_excluded(rel)


def test_ordinary_platform_paths_are_not_excluded():
    assert not b.boundary_path_excluded("risk/manager.py")
    assert not b.boundary_path_excluded("docs/ai/ASSISTANT_LOCAL_MODEL.md")


def test_hf_rows_are_refused_in_boundary_mode(fixture_repo, tmp_path):
    with pytest.raises(b.BoundaryViolation):
        _build(fixture_repo, tmp_path / "x", boundary_clean=True, hf_pinned=tmp_path / "pinned.json")


def test_verify_refuses_a_data_file_edited_after_the_build(fixture_repo, tmp_path):
    out = tmp_path / "bc"
    _build(fixture_repo, out, boundary_clean=True)
    train = out / "train.jsonl"
    train.write_text(
        train.read_text(encoding="utf-8")
        + json.dumps({"kind": "trades", "source": "examples/results/trades.csv",
                      "messages": [{"role": "user", "content": "XAUUSD 2381.40"}]}) + "\n",
        encoding="utf-8",
    )  # fmt: skip
    problems = b.verify_boundary_manifest(out)
    assert any("sha256 differs" in p for p in problems)
    assert any("rescan found" in p for p in problems)


def test_verify_refuses_a_manifest_flag_flipped_by_hand(fixture_repo, tmp_path):
    out = tmp_path / "std"
    _build(fixture_repo, out)
    mpath = out / "data_manifest.json"
    m = json.loads(mpath.read_text())
    m["boundary"] = {"mode": "boundary_clean", "boundary_clean": True, "audit_version": b.BOUNDARY_AUDIT_VERSION,
                     "kinds_used": {"docs": 1}, "data_files_sha256": {}}  # fmt: skip
    mpath.write_text(json.dumps(m))
    problems = b.verify_boundary_manifest(out)
    assert any("attestation" in p for p in problems)
    assert any("rescan found" in p or "not the one the boundary block attests" in p for p in problems)
