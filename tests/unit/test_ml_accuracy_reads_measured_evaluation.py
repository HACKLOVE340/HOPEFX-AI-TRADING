"""``/api/ml/accuracy`` must report what training measured.

The endpoint had a function-scope ``import asyncio`` inside its
``if accuracy == 0.0`` branch. Python binds a name that is imported anywhere in
a function as local for the *entire* function body, so the
``await asyncio.to_thread(p.read_text)`` that reads the eval file — which runs
*before* that branch — raised

    cannot access local variable 'asyncio' where it is not associated with a value

The surrounding ``except Exception`` logged it at DEBUG and moved to the next
candidate file. Every candidate failed the same way, so the endpoint always fell
through to the "No evaluation data found. Run: python ml/train_with_macro.py
--years 8" note with all-zero metrics, regardless of what training had written.

That note is what the operator saw. It said the models were untrained; in fact
the measurements existed on disk and were being discarded on read.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest


def _call_accuracy(monkeypatch, root: Path):
    """Run the endpoint with its ``ml/`` lookup redirected at ``root``.

    The handler resolves eval paths from ``Path(__file__).parent.parent /
    "ml"``, so redirecting the module's ``__file__`` is what points it at the
    sandbox. ``monkeypatch.setattr`` on the module attribute works because the
    handler reads that global at call time.

    ``root`` is the directory that holds ``ml/`` — i.e. the pytest ``tmp_path``,
    not ``tmp_path / "ml"``. Conflating the two made this helper point the
    handler one directory above the fixture, where no eval file exists, and the
    test then failed for a reason unrelated to the defect it guards.
    """
    from api import ml as ml_api

    (root / "api").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ml_api, "__file__", str(root / "api" / "ml.py"))

    class _User:
        pass

    result = asyncio.run(ml_api.get_accuracy(user=_User()))
    return result.model_dump() if hasattr(result, "model_dump") else result


def test_measured_accuracy_is_read_not_discarded(tmp_path, monkeypatch):
    """A written eval file must produce its numbers, not the training prompt."""
    saved = tmp_path / "ml" / "saved_models"
    saved.mkdir(parents=True)
    (saved / "advanced_oos_meta.json").write_text(
        json.dumps(
            {
                "model_file": "advanced_oos.pkl",
                "oos_accuracy": 0.5516,
                "oos_f1": 0.582,
                "oos_auc": 0.537,
                "oos_n": 756,
                "oos_period": "2023-02-20 → 2026-02-24",
            }
        )
    )

    result = _call_accuracy(monkeypatch, tmp_path)

    assert result["accuracy"] == pytest.approx(0.5516), (
        f"the endpoint did not read the eval file it was given; note was: {result.get('note')!r}"
    )
    assert result["total_signals"] == 756
    assert "No evaluation data found" not in str(result.get("note") or "")


def test_absent_eval_file_still_says_so(tmp_path, monkeypatch):
    """With genuinely nothing measured, the prompting note is correct.

    The fix must not turn an honest absence into a fabricated number.
    """
    (tmp_path / "ml" / "saved_models").mkdir(parents=True)
    # The route's last resort is the live engine's predict/fallback counters, which another test in
    # the same process may have advanced (measured: a 1-prediction engine under `-n 3`). Nothing
    # measured means those are empty too.
    import ml.inference_engine as _ie

    class _IdleEngine:
        def health(self) -> dict:
            return {"predict_count": 0, "fallback_count": 0}

    monkeypatch.setattr(_ie, "get_inference_engine", lambda: _IdleEngine())

    result = _call_accuracy(monkeypatch, tmp_path)

    # Re-pinned 2026-11-29: this asserted `accuracy == 0.0`, which is the
    # fabricated number the docstring above forbids — 0.0 over 0 signals reads
    # as "always wrong". Nothing measured is None, and every metric with it.
    assert result["total_signals"] == 0
    for key in ("accuracy", "precision", "recall", "f1", "sharpe", "win_rate"):
        assert result[key] is None, f"{key}={result[key]!r} reported over zero signals"
    assert "No evaluation data found" in str(result.get("note") or "")


def _write_meta(tmp_path, **fields):
    saved = tmp_path / "ml" / "saved_models"
    saved.mkdir(parents=True, exist_ok=True)
    (saved / "advanced_oos_meta.json").write_text(json.dumps({"model_file": "advanced_oos.pkl", **fields}))


def test_an_accuracy_with_no_sample_count_is_not_reported(tmp_path, monkeypatch):
    """A file naming an accuracy but no sample size has not measured one we can state."""
    _write_meta(tmp_path, oos_accuracy=0.61, oos_f1=0.5)

    result = _call_accuracy(monkeypatch, tmp_path)

    assert result["total_signals"] == 0
    assert result["accuracy"] is None, result
    assert str(ml_floor()) in result["note"], result["note"]


def test_an_accuracy_below_the_sample_floor_is_withheld(tmp_path, monkeypatch):
    """Twelve bars cannot carry an accuracy: the figure is withheld, the count kept."""
    _write_meta(tmp_path, oos_accuracy=0.75, oos_f1=0.7, oos_auc=0.6, oos_n=ml_floor() - 1)

    result = _call_accuracy(monkeypatch, tmp_path)

    assert result["total_signals"] == ml_floor() - 1
    for key in ("accuracy", "precision", "recall", "f1"):
        assert result[key] is None, f"{key}={result[key]!r} reported below the floor"
    assert str(ml_floor()) in result["note"], result["note"]


def test_an_accuracy_at_the_sample_floor_is_reported(tmp_path, monkeypatch):
    """The positive control: at the floor the measured figure comes through unchanged."""
    _write_meta(tmp_path, oos_accuracy=0.55, oos_f1=0.5, oos_n=ml_floor())

    result = _call_accuracy(monkeypatch, tmp_path)

    assert result["accuracy"] == pytest.approx(0.55)
    assert result["total_signals"] == ml_floor()


def test_a_measured_zero_is_not_mistaken_for_absence(tmp_path, monkeypatch):
    """`or`-chains read a real 0.0 as missing; a measured zero must survive as zero."""
    _write_meta(tmp_path, oos_accuracy=0.55, oos_f1=0.0, oos_n=ml_floor())

    result = _call_accuracy(monkeypatch, tmp_path)

    assert result["f1"] == 0.0


def ml_floor() -> int:
    from api import ml as ml_api

    return ml_api.MIN_ACCURACY_SAMPLES


def test_asyncio_is_not_shadowed_in_the_accuracy_handler() -> None:
    """Guard the specific defect: no function-local `import asyncio`.

    A local binding makes the name unusable above it. This is a source check
    because the failure is invisible at runtime — the exception is swallowed
    and only a DEBUG log records it.
    """
    import inspect

    from api import ml as ml_api

    source = inspect.getsource(ml_api.get_accuracy)
    # Ignore comment lines that explain the rule.
    code_lines = [line for line in source.splitlines() if not line.lstrip().startswith("#")]
    offending = [line for line in code_lines if line.strip().startswith("import asyncio")]
    assert not offending, (
        "get_accuracy must not import asyncio locally: a binding anywhere in the "
        "function makes `asyncio` local for the whole body, and the "
        "`await asyncio.to_thread(...)` above it then raises UnboundLocalError. "
        f"Found: {offending}"
    )


@pytest.mark.parametrize(("n", "stated"), [(30, False), (99, False), (100, True), (101, True)])
def test_the_owner_floor_is_one_hundred_samples(tmp_path, monkeypatch, n, stated):
    """Owner decision 2026-11-29: classification metrics need >= 100 measured samples.

    Literal numbers on purpose: the tests above follow the constant, so they cannot
    notice the floor being moved. This one fails if it is anything but 100.
    """
    _write_meta(tmp_path, oos_accuracy=0.6, oos_f1=0.55, oos_n=n)

    result = _call_accuracy(monkeypatch, tmp_path)

    if stated:
        assert result["accuracy"] == pytest.approx(0.6)
        assert result["f1"] == pytest.approx(0.55)
    else:
        for key in ("accuracy", "precision", "recall", "f1"):
            assert result[key] is None, (key, result)
