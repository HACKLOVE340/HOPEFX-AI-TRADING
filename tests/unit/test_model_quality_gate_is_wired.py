# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`ml/model_quality_gate.py` had no caller. Now it has the right one.

The module is well built: `ModelQualityGate.require_pass()` raises rather than
returning a falsy result, `evaluate()` treats a missing score as a FAILURE
rather than a zero, and every refusal carries a reason code. It was invoked by
nothing — only its own tests. A fail-closed gate nobody calls is the shape this
repository keeps finding, and it is worse than no gate, because it reads to a
reviewer as though model quality is checked.

## It was pointed at the wrong place first

The obvious guess is `ml/model_registry.py::promote()` — model quality, model
promotion. That is wrong, and the module's own docstring says so: it exists to
be consulted *"before a candidate reaches paper or live execution"*. That is
the inference path, not the promotion path. Registry promotion already has its
own gate (OOS accuracy, p-value, Sharpe, PnL reconciliation); this one is about
whether a *prediction* can be trusted right now.

## The three signals already existed, judged ad hoc

`ml/inference_engine.py::predict()` was already making all three judgements
inline, as strings in an evidence blob, with a bare `0.3` for the threshold:

    "calibration_state":  "isotonic" if self._calibrator is not None else "raw",
    "drift_state":        "detected" if drift else "clear_or_unavailable",
    "data_quality_state": "valid" if data_quality >= 0.3 else "degraded",

and `data_quality` itself is computed under a comment reading "for downstream
gating" — then used only to set a Prometheus gauge. Nothing gated on it.

So the wiring replaces three hand-rolled judgements with the component built to
make them, and every threshold is taken from a value this file was already
using (`_DRIFT_Z_THRESHOLD`, and the `0.3` now named rather than inline). None
is invented, which matters: a gate configured with numbers nobody chose is a
gate that fails at a boundary nobody agreed to.

## What is deliberately NOT changed here

Whether a failing snapshot stops a trade. It is recorded and exposed by
default, and refuses only under `MODEL_QUALITY_BLOCK=true` — the same shape as
the existing `DRIFT_BLOCK`. Silently changing when this system declines to
trade is not a side effect a wiring commit gets to have; that is the owner's
call, and it is tracked separately alongside the `DRIFT_BLOCK` default.
"""

from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def _engine():
    """An engine instance without loading models — only the gate path is under test."""
    from ml.inference_engine import InferenceEngine

    return InferenceEngine.__new__(InferenceEngine)


class TestTheGateHasAProductionCaller:
    def test_something_outside_its_own_module_and_tests_imports_it(self) -> None:
        # Parsed, not grepped: a substring search for "ModelQualityGate" would
        # also match this docstring and the module's own definition.
        import ast
        import pathlib

        from scripts.repo_scan import iter_tracked_files

        repo = pathlib.Path(__file__).resolve().parents[2]
        callers = []
        # `iter_tracked_files`, not `repo.rglob()`: a filesystem walk also
        # descends into `.claude/worktrees/agent-*/`, an untracked copy of
        # this repository another agent's worktree may have checked out.
        for path in iter_tracked_files(repo, "*.py"):
            rel = path.relative_to(repo).as_posix()
            if rel.startswith(("tests/", ".venv/")) or "__pycache__" in rel:
                continue
            if rel == "ml/model_quality_gate.py":
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("model_quality_gate"):
                    callers.append(rel)
                    break

        assert callers, "nothing in production imports ml.model_quality_gate — the gate is still dead"


class TestPredictActuallyRunsIt:
    """Methods existing is not the gate running.

    The first version of this file proved `_evaluate_model_quality` and
    `_enforce_model_quality` behaved correctly and that something imported the
    module — all of which was true while `predict()` still called neither. That
    is the same "registration is not execution" gap the agent sweep hit one
    commit earlier, so it is asserted here directly.
    """

    def test_predict_calls_both_the_evaluation_and_the_enforcement(self) -> None:
        import ast
        import inspect
        import textwrap

        from ml.inference_engine import InferenceEngine

        source = textwrap.dedent(inspect.getsource(InferenceEngine.predict))
        called = {
            node.func.attr
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        assert "_evaluate_model_quality" in called, "predict() never evaluates model quality"
        assert "_enforce_model_quality" in called, "predict() evaluates quality and never acts on it"

    def test_the_evidence_payload_carries_the_gates_verdict(self) -> None:
        import inspect

        from ml.inference_engine import InferenceEngine

        source = inspect.getsource(InferenceEngine.predict)
        assert "model_quality_passed" in source
        assert "model_quality_reasons" in source


class TestTheScoresComeFromRealSignals:
    def test_no_recorded_calibration_is_unmeasured_not_zero(self, tmp_path) -> None:
        """No calibration_report.json -> score is None, and the gate fails closed.

        These two tests used to assert the presence semantics:
        `_calibrator = None` scored exactly 0.0 and `_calibrator = object()`
        scored exactly 1.0. That was faithful to the code at the time and the
        code was wrong: it measured whether a pickle had loaded, so a
        badly-fitted calibrator cleared any MIN_CALIBRATION and a
        well-calibrated raw model failed every threshold above zero.

        Training now records a real 1 - ECE (ml/calibration_metrics.py) and the
        engine reads it. Absence is absence: None, not 0.0 and not 1.0.
        """
        # The comparison below needs the ABSENCE it is named for, so it creates
        # that absence instead of hoping for it. This test previously called the
        # engine with no patching at all and read whatever `ml/saved_models/
        # calibration_report.json` happened to contain — so it passed only while
        # that file did not exist, and flipped to a false failure the moment a
        # real report was committed with calibration_score 0.949. Nothing caught
        # it because CI never runs (F-CI-GATES-NEVER-RAN, owner-blocked).
        from unittest.mock import patch

        engine = _engine()
        engine._calibrator = None
        with patch("ml.inference_engine._saved", return_value=tmp_path / "absent.json"):
            assert engine._recorded_calibration_score() is None

            snapshot = engine._evaluate_model_quality(drift_z=0.0, data_quality=1.0)
        assert snapshot is not None
        assert snapshot.calibration_score is None
        assert snapshot.calibration_ok is False, "an unmeasured gate is not a passed gate"

    def test_a_recorded_score_is_what_the_gate_sees(self, tmp_path) -> None:
        """A loaded calibrator object no longer confers a perfect score.

        The measured number decides, and nothing else does — which is the whole
        point of replacing the presence signal.
        """
        import json
        from unittest.mock import patch

        from ml.calibration_metrics import calibration_report

        n = 400
        report = calibration_report(np.full(n, 0.98), np.array([1] * (n // 2) + [0] * (n // 2)))
        assert report is not None and report.calibration_score < 0.6

        path = tmp_path / "calibration_report.json"
        path.write_text(json.dumps(report.as_dict()))

        engine = _engine()
        engine._calibrator = object()  # present, and now irrelevant
        with patch("ml.inference_engine._saved", return_value=path):
            snapshot = engine._evaluate_model_quality(drift_z=0.0, data_quality=1.0)

        assert snapshot is not None
        assert snapshot.calibration_score == pytest.approx(report.calibration_score)
        assert snapshot.calibration_score < 1.0, (
            "an overconfident model must not score 1.0 just because a calibrator object exists"
        )

    def test_drift_above_the_engines_own_threshold_fails(self) -> None:
        from ml.inference_engine import _DRIFT_Z_THRESHOLD

        engine = _engine()
        engine._calibrator = object()
        snapshot = engine._evaluate_model_quality(drift_z=_DRIFT_Z_THRESHOLD + 1.0, data_quality=1.0)
        assert snapshot is not None
        assert snapshot.drift_ok is False
        assert not snapshot.passed

    def test_drift_below_the_threshold_passes(self) -> None:
        from ml.inference_engine import _DRIFT_Z_THRESHOLD

        engine = _engine()
        engine._calibrator = object()
        snapshot = engine._evaluate_model_quality(drift_z=_DRIFT_Z_THRESHOLD - 1.0, data_quality=1.0)
        assert snapshot is not None
        assert snapshot.drift_ok is True

    def test_degraded_data_quality_fails(self) -> None:
        engine = _engine()
        engine._calibrator = object()
        snapshot = engine._evaluate_model_quality(drift_z=0.0, data_quality=0.1)
        assert snapshot is not None
        assert snapshot.data_quality_ok is False
        assert "DATA_QUALITY_BELOW_THRESHOLD" in snapshot.reason_codes
        assert snapshot.blocking_reasons == ("DATA_QUALITY_BELOW_THRESHOLD",)

    def test_an_unmeasured_drift_score_is_absent_not_zero(self) -> None:
        # Rule 2. `None` must not be read as "no drift" — the gate's own
        # evaluate() already treats a missing score as a failure, and the
        # wiring must pass the absence through rather than substituting 0.0.
        engine = _engine()
        engine._calibrator = object()
        snapshot = engine._evaluate_model_quality(drift_z=None, data_quality=1.0)
        assert snapshot is not None
        assert snapshot.drift_ok is False


class TestBlockingIsOptOutAndFailsClosed:
    def test_by_default_a_failing_snapshot_does_not_raise(self, monkeypatch) -> None:
        # Today's behaviour: degraded quality is recorded, not refused.
        # Changing that is the owner's decision, not a side effect of wiring.
        import ml.inference_engine as ie

        monkeypatch.setattr(ie, "_MODEL_QUALITY_BLOCK", False)
        engine = _engine()
        engine._calibrator = None
        snapshot = engine._evaluate_model_quality(drift_z=999.0, data_quality=0.0)
        assert snapshot is not None
        assert not snapshot.passed
        # No exception: the caller decides.
        engine._enforce_model_quality(snapshot)

    def test_with_blocking_enabled_a_failing_snapshot_raises(self, monkeypatch) -> None:
        import ml.inference_engine as ie

        monkeypatch.setattr(ie, "_MODEL_QUALITY_BLOCK", True)
        engine = _engine()
        engine._calibrator = None
        snapshot = engine._evaluate_model_quality(drift_z=999.0, data_quality=0.0)
        with pytest.raises(RuntimeError) as excinfo:
            engine._enforce_model_quality(snapshot)
        # RuntimeError specifically: HOPEFXDecisionEngine._phase2_ml treats that
        # type as a hard ML filter rather than falling back to base confidence.
        assert "quality" in str(excinfo.value).lower()

    def test_with_blocking_enabled_an_unevaluable_snapshot_also_raises(self, monkeypatch) -> None:
        # A gate that could not be evaluated is not a gate that passed.
        import ml.inference_engine as ie

        monkeypatch.setattr(ie, "_MODEL_QUALITY_BLOCK", True)
        with pytest.raises(RuntimeError):
            _engine()._enforce_model_quality(None)

    def test_with_blocking_disabled_an_unevaluable_snapshot_does_not_raise(self, monkeypatch) -> None:
        import ml.inference_engine as ie

        monkeypatch.setattr(ie, "_MODEL_QUALITY_BLOCK", False)
        _engine()._enforce_model_quality(None)

    def test_a_passing_snapshot_never_raises_even_when_blocking(self, monkeypatch, tmp_path) -> None:
        # A gate that refuses everything is indistinguishable from a working
        # one until somebody tries to use it.
        #
        # This used to get a passing snapshot from `engine._calibrator =
        # object()`, back when a loaded calibrator scored a flat 1.0. It now
        # takes a recorded calibration report, because a measured score is the
        # only thing that can pass — which is the point of the change, and has
        # an operational consequence worth naming here: with
        # MODEL_QUALITY_BLOCK=true and no calibration_report.json on disk, the
        # engine refuses every prediction. That is correct fail-closed
        # behaviour (do not run block-mode on a model nobody calibrated), but
        # it means enabling block mode now requires a training run that
        # measured calibration.
        import json

        import ml.inference_engine as ie
        from ml.calibration_metrics import calibration_report

        probs, labels = [], []
        for conf in (0.2, 0.4, 0.6, 0.8):
            n = 250
            hits = int(round(conf * n))
            probs.extend([conf] * n)
            labels.extend([1] * hits + [0] * (n - hits))
        report = calibration_report(np.array(probs), np.array(labels))
        assert report is not None and report.calibration_score > 0.9

        path = tmp_path / "calibration_report.json"
        path.write_text(json.dumps(report.as_dict()))

        monkeypatch.setattr(ie, "_MODEL_QUALITY_BLOCK", True)
        monkeypatch.setattr(ie, "_saved", lambda _name: path)
        engine = _engine()
        snapshot = engine._evaluate_model_quality(drift_z=0.0, data_quality=1.0)
        assert snapshot is not None and snapshot.passed
        engine._enforce_model_quality(snapshot)

    def test_an_unmeasured_calibration_is_reported_and_does_not_block(self, monkeypatch, tmp_path) -> None:
        """Unmeasured is neither a pass nor a measured failure.

        This test used to assert the opposite — that blocking against an
        uncalibrated model refuses every prediction. That was correct against the
        old single-code gate and wrong as a deployment: the calibrator is absent
        on this platform, so with MODEL_QUALITY_BLOCK defaulting on, refusing
        absence would have been a total inference outage dressed as safety. The
        owner's decision on ADR 0019 was to make the gates work together, so the
        gate now separates the two states: `passed` is still False (nothing
        claims it passed), `unmeasured` names the signal, and only a *measured*
        failure raises.
        """
        import json

        import ml.inference_engine as ie

        # Absence must be CONSTRUCTED, not assumed. This test asserted
        # `unmeasured == ("calibration",)` while reading whatever
        # `ml/saved_models/calibration_report.json` happened to hold, so it passed
        # only while that file was absent and flipped to a false failure when a
        # real report (score 0.949) was committed. The labelled failure below is
        # measured, so the present-report path still has to work: the engine is
        # pointed at a missing file for the absence case and at the real report
        # for the drift case, which is the point — one of two states, not
        # whichever state the tree is in today.
        monkeypatch.setattr(ie, "_MODEL_QUALITY_BLOCK", True)
        engine = _engine()
        engine._calibrator = None
        absent = tmp_path / "absent.json"
        monkeypatch.setattr(ie, "_saved", lambda _name: absent)
        snapshot = engine._evaluate_model_quality(drift_z=0.0, data_quality=1.0)
        assert snapshot is not None and not snapshot.passed
        assert snapshot.unmeasured == ("calibration",)
        assert snapshot.blocking_reasons == ()
        engine._enforce_model_quality(snapshot)  # reported, not refused

        # A *measured* failure does raise — otherwise the flag would be
        # "report only" and the separation would have removed the gate.
        real_report = tmp_path / "calibration_report.json"
        real_report.write_text(json.dumps({"calibration_score": 0.95, "single_class": False}))
        monkeypatch.setattr(ie, "_saved", lambda _name: real_report)
        failing = engine._evaluate_model_quality(drift_z=10.0, data_quality=1.0)
        assert failing is not None and failing.blocking_reasons == ("DRIFT_ABOVE_THRESHOLD",)
        with pytest.raises(RuntimeError, match="model quality gate failed"):
            engine._enforce_model_quality(failing)


class TestThresholdsAreTheOnesTheFileAlreadyUsed:
    def test_the_drift_ceiling_is_the_engines_existing_constant(self) -> None:
        import ml.inference_engine as ie

        engine = _engine()
        engine._calibrator = object()
        gate = engine._model_quality_gate()
        assert gate.maximum_drift == ie._DRIFT_Z_THRESHOLD

    def test_the_data_quality_floor_is_the_previously_inline_value(self) -> None:
        # predict() used a bare `0.3` for "valid" vs "degraded". It is now a
        # named constant feeding the gate, so the boundary has one definition.
        import ml.inference_engine as ie

        assert ie._MIN_DATA_QUALITY == 0.3
        assert _engine()._model_quality_gate().minimum_data_quality == 0.3
