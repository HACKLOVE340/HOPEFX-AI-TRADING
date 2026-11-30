"""CANDOR reference-gap extractor (R-97). Synthetic CSVs only: no corpus data is in git."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.evals import candor_reference as cr


def _write(p: Path, rows: list[tuple[str, float, float]], header: str = "speaker,start,stop") -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(header + "\n" + "\n".join(f"{s},{a},{b}" for s, a, b in rows) + "\n")


def test_gaps_are_floor_transfers_only_in_ms(tmp_path: Path) -> None:
    _write(
        tmp_path / "c1" / "transcription" / "transcript_audiophile.csv",
        [("A", 0.0, 2.0), ("A", 2.5, 3.0), ("B", 3.2, 5.0), ("A", 4.9, 6.0)],
    )
    gaps = cr.reference_gaps_ms(tmp_path)
    # A->A is not a floor transfer; B starts 200 ms after A; A overlaps B by 100 ms.
    assert gaps == pytest.approx([200.0, -100.0])


def test_absent_root_is_unmeasured_with_instructions(tmp_path: Path) -> None:
    out = cr.summarise(tmp_path / "missing")
    assert out["status"] == "UNMEASURED"
    assert "huggingface.co/datasets/betterup" in out["reason"]
    assert out["n"] == 0


def test_missing_columns_refuse_with_the_names_found(tmp_path: Path) -> None:
    _write(tmp_path / "c1" / "transcript_audiophile.csv", [("A", 0, 1)], header="who,begin,end")
    with pytest.raises(cr.CandorSchemaError, match="who"):
        cr.reference_gaps_ms(tmp_path)


def test_summary_is_aggregate_only(tmp_path: Path) -> None:
    _write(
        tmp_path / "c1" / "transcript_audiophile.csv",
        [("spk_zq7", 0, 1), ("spk_xk2", 1.3, 2), ("spk_zq7", 2.1, 3), ("spk_xk2", 3.5, 4)],
    )
    out = cr.summarise(tmp_path)
    assert out["status"] == "MEASURED"
    assert out["n"] == 3 and out["conversations"] == 1
    assert set(out["quantiles_ms"]) == {"p10", "p25", "p50", "p75", "p90"}
    # No per-turn values or speaker labels leave the extractor in the summary.
    assert "gaps" not in out and "spk_" not in str(out)


def test_root_inside_the_repository_is_refused(tmp_path: Path) -> None:
    repo = Path(cr.__file__).resolve().parents[2]
    with pytest.raises(cr.CandorLocationError):
        cr.reference_gaps_ms(repo / "data" / "candor")
