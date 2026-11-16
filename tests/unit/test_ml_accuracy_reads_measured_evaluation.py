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
        "the endpoint did not read the eval file it was given; note was: "
        f"{result.get('note')!r}"
    )
    assert result["total_signals"] == 756
    assert "No evaluation data found" not in str(result.get("note") or "")


def test_absent_eval_file_still_says_so(tmp_path, monkeypatch):
    """With genuinely nothing measured, the prompting note is correct.

    The fix must not turn an honest absence into a fabricated number.
    """
    (tmp_path / "ml" / "saved_models").mkdir(parents=True)

    result = _call_accuracy(monkeypatch, tmp_path)

    assert result["accuracy"] == 0.0
    assert "No evaluation data found" in str(result.get("note") or "")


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
    code_lines = [
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    ]
    offending = [
        line for line in code_lines if line.strip().startswith("import asyncio")
    ]
    assert not offending, (
        "get_accuracy must not import asyncio locally: a binding anywhere in the "
        "function makes `asyncio` local for the whole body, and the "
        "`await asyncio.to_thread(...)` above it then raises UnboundLocalError. "
        f"Found: {offending}"
    )
