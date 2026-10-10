# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Machine Learning Module

This module provides machine learning models for trading.

Model types:
- LSTM (Long Short-Term Memory) - Price prediction
- Random Forest - Signal classification
- Feature engineering - Technical indicators

Components:
- Feature engineering
- Model training
- Model evaluation
- Prediction generation
- Model versioning and storage
"""

try:
    from .features import TechnicalFeatureEngineer
    from .models import BaseMLModel, LSTMPricePredictor, RandomForestTradingClassifier
except ImportError as _ml_import_err:
    # Heavy ML dependencies (numpy, pandas, etc.) may be absent in minimal
    # environments such as the CI Gate D run, which only exercises the model
    # registry checks in ml/verify_model.py and does not need these classes.
    # Stub classes raise a clear ImportError on instantiation so the failure
    # mode is explicit rather than a confusing AttributeError on None.
    _msg = (
        f"ML feature/model classes unavailable — missing dependencies: {_ml_import_err}. "
        "Install requirements.txt to enable full ML functionality."
    )

    class _MissingMLClass:
        """Placeholder raised when required ML deps are not installed."""

        _error_msg: str = _msg

        def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise ImportError(self._error_msg)

    class TechnicalFeatureEngineer(_MissingMLClass):  # type: ignore[no-redef]
        pass

    class BaseMLModel(_MissingMLClass):  # type: ignore[no-redef]
        pass

    class LSTMPricePredictor(_MissingMLClass):  # type: ignore[no-redef]
        pass

    class RandomForestTradingClassifier(_MissingMLClass):  # type: ignore[no-redef]
        pass


# RL nuclear decision agent path constant — used by NuclearHopeFXSupervisor
RL_NUCLEAR_MODEL_PATH: str = "ml/rl_models/nuclear_decision_ppo.zip"
RL_NUCLEAR_VECNORM_PATH: str = "ml/rl_models/nuclear_decision_vecnorm.pkl"

__all__ = [
    "RL_NUCLEAR_MODEL_PATH",
    "RL_NUCLEAR_VECNORM_PATH",
    "BaseMLModel",
    "LSTMPricePredictor",
    "RandomForestTradingClassifier",
    "StackingEnsemblePredictor",
    "TechnicalFeatureEngineer",
    "create_ml_router",
    "get_active_model",
    "get_advanced_predictor",
    "get_inference_engine",
    "get_model_version",
    "get_online_learner",
    "get_predictor",
]

# Module metadata
__version__ = "1.0.0"

# ── Macro-aware model loader ──────────────────────────────────────────────────
import hashlib as _hashlib
import os as _os
import json as _json
import logging as _logging
from dataclasses import dataclass as _dataclass
from pathlib import Path as _Path
from typing import Any as _Any
from api.error_details import safe_error

_ml_logger = _logging.getLogger(__name__)
from ml.model_paths import model_dir as _model_dir
from ml.model_paths import packaged_model_dir as _packaged_model_dir

# The directory models are written to and looked for first. This used to be the
# packaged path computed from __file__, which ignored ML_MODEL_DIR — so a
# deployment that set it (Helm sets /app/data/models) retrained into a directory
# this module never read, and kept serving the artifacts baked into the image.
_SAVED = _model_dir()
# Checksums cover the committed artifacts CI verifies, which live in the
# packaged directory regardless of where a deployment retrains to.
_PACKAGED = _packaged_model_dir()
_CHECKSUM_FILE = _PACKAGED / "model_checksums.json"


def _checksum_file_for(directory: _Path) -> _Path:
    """The integrity baseline for *directory*.

    Checksums are per directory. They used to be a single file covering the
    packaged models, which was consistent while the packaged directory was the
    only one ever loaded. Once ML_MODEL_DIR became a real read location, a
    retrained advanced_oos.pkl there had the same *name* as the packaged one
    and different bytes, so it was refused with "MODEL INTEGRITY FAILURE ...
    may have been tampered with" — defeating the point of resolving the
    variable at all, and reporting a path change as a security incident.
    """
    return directory / "model_checksums.json"


# The directory the environment named at import. Compared against `_SAVED` so a
# deliberate reassignment can be told apart from the configured default.
_ENV_RESOLVED = _model_dir()


def _saved(name: str) -> _Path:
    """Resolve artifact *name* under `_SAVED`, falling back to the packaged copy.

    `_SAVED` is a seam: callers and tests reassign it to point the package at a
    specific directory. The first version of this helper delegated to
    `find_model_file`, which resolves from the environment and the packaged
    directory and never consulted `_SAVED` — so redirecting it silently stopped
    working and an isolated fixture directory read the committed models instead.

    The fallback still applies to the *configured* directory, because a pod
    whose `ML_MODEL_DIR` is empty must not end up with no model at all. It does
    not apply once `_SAVED` has been reassigned: that is an explicit instruction
    to read that directory and nowhere else.

    Returns a path that may not exist, so callers keep the missing-model
    handling they already have.
    """
    candidate = _SAVED / name
    if candidate.exists():
        return candidate

    if _SAVED == _ENV_RESOLVED and _SAVED != _PACKAGED:
        fallback = _PACKAGED / name
        if fallback.exists():
            _ml_logger.warning(
                "%r is not in the configured model directory %s; using the packaged copy. "
                "Retrained artifacts there are not being served.",
                name,
                _SAVED,
            )
            return fallback

    return candidate


# ── PyTorch availability check ────────────────────────────────────────────────
try:
    import torch as _torch  # noqa: F401

    _TORCH_AVAILABLE = True
except ImportError:
    _TORCH_AVAILABLE = False
    _ml_logger.warning(
        "PyTorch is not installed. The following ML components will be disabled: "
        "LSTM signal layer, RL/PPO agent (RLAgent), EWC online learner. "
        "Install with: pip install torch>=2.1.1  "
        "These components will fall back to stubs — predictions may be degraded."
    )

# Loaded model instances (None until first call to get_active_model())
_macro_xgb: _Any | None = None
_macro_rf: _Any | None = None
_baseline_xgb: _Any | None = None
_baseline_rf: _Any | None = None
_model_version: str = "none"


def _sha256(path: _Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    h = _hashlib.sha256()
    with _Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# Environments where bootstrapping an integrity baseline from whatever happens
# to be on disk is acceptable. Anything else -- production, staging, a typo --
# requires a baseline that already exists.
_BOOTSTRAP_OK_ENVS = frozenset({"development", "dev", "test", "testing", "local"})


def _bootstrap_allowed(directory: _Path) -> bool:
    """Whether *directory* may have its integrity baseline created on demand.

    Two cases are legitimate:

    * a recognised development environment, where no baseline has been shipped;
    * any directory that is not the packaged one -- notably ``ML_MODEL_DIR``,
      which holds models an operator's own retrain job just wrote. There is no
      shipped baseline for those and could not be.

    The packaged directory in production is the case that is not legitimate: its
    baseline is committed alongside the artefacts it covers, so a missing one
    means the file was removed, not that none was ever made.
    """
    if directory.resolve() != _PACKAGED.resolve():
        return True
    return _os.getenv("APP_ENV", "development").strip().lower() in _BOOTSTRAP_OK_ENVS


def _verify_checksum(path: _Path) -> bool:
    """
    Verify a model file against the stored SHA-256 checksum.

    Returns False -- refusing the load -- when the file does not match its
    recorded checksum, and, in production, when there is no usable record to
    match it against.

    This check gates a ``pickle.load`` (see ``_try_load``), so what it permits
    is arbitrary code execution, not merely a wrong prediction. It used to
    return True in three separate cases:

    1. the checksum file did not exist -- it recorded a baseline from whatever
       was on disk and allowed the load;
    2. the checksum file could not be parsed -- "skipping verification";
    3. the file was not listed in the baseline -- it recorded and allowed.

    Each is a one-step bypass: delete the baseline, corrupt it, or give the
    payload a name the baseline does not mention. Worse, ``model_checksums.json``
    was not committed, so case 1 fired on **every fresh deployment** -- the
    check established its own reference from the artefacts it was meant to
    verify, on every container start, and could only ever have detected
    tampering that happened after the first load inside a container that was
    about to be replaced anyway.

    The baseline is now committed for the packaged directory, and the three
    fail-open branches refuse in production instead. Bootstrapping remains for
    development and for ``ML_MODEL_DIR``, where the operator's own retrain job
    wrote the files and no shipped baseline can exist.
    """
    checksum_file = _checksum_file_for(path.parent)
    if not checksum_file.exists():
        if _bootstrap_allowed(path.parent):
            _record_checksums(path.parent)
            return True
        _ml_logger.critical(
            "MODEL INTEGRITY BASELINE MISSING: %s does not exist. It is committed "
            "with the packaged models, so its absence means it was removed. Refusing "
            "to load %s rather than trusting the file to describe itself.",
            checksum_file,
            path.name,
        )
        return False

    try:
        stored = _json.loads(checksum_file.read_text())
    except Exception as exc:
        if _bootstrap_allowed(path.parent):
            _ml_logger.warning("Could not read model checksums: %s — skipping verification", exc)
            return True
        _ml_logger.critical(
            "MODEL INTEGRITY BASELINE UNREADABLE: %s (%s). Refusing to load %s.",
            checksum_file,
            exc,
            path.name,
        )
        return False

    name = path.name
    if name not in stored:
        if _bootstrap_allowed(path.parent):
            _record_checksums(path.parent)
            return True
        _ml_logger.critical(
            "MODEL NOT IN INTEGRITY BASELINE: %s is not listed in %s. A model file "
            "that arrived without being recorded is exactly what this check exists "
            "to catch. Refusing to load it.",
            name,
            checksum_file,
        )
        return False

    actual = _sha256(path)
    if actual != stored[name]:
        _ml_logger.critical(
            "MODEL INTEGRITY FAILURE: %s checksum mismatch. "
            "Expected %s, got %s. "
            "The file may have been tampered with. Refusing to load.",
            name,
            stored[name][:16] + "...",
            actual[:16] + "...",
        )
        return False
    return True


#: Every file extension this package treats as a model artifact. The baseline
#: must cover all of them: `_verify_checksum` bootstraps a directory by calling
#: `_record_checksums`, so an artifact kind that loop skips is one the "not in
#: baseline" branch re-bootstraps and re-allows on every single load — the
#: refusal is unreachable for it, forever. This was `*.pkl` only, and the
#: evidence is committed: `ml/saved_models/rl/model_checksums.json` is `{}`
#: beside a 189 KB `hopefx_ppo.zip`, which is exactly what that loop wrote.
_ARTIFACT_SUFFIXES = frozenset({".pkl", ".zip", ".pt", ".h5", ".joblib", ".onnx", ".safetensors"})


def _record_checksums(directory: _Path | None = None) -> None:
    """Write SHA-256 checksums for every model artifact in *directory*.

    Defaults to the packaged directory, whose baseline is committed and
    verified in CI.
    """
    target = directory or _PACKAGED
    try:
        checksums = {}
        for pkl in sorted(target.iterdir()):
            if not pkl.is_file() or pkl.suffix not in _ARTIFACT_SUFFIXES:
                continue
            checksums[pkl.name] = _sha256(pkl)
        # Trailing newline so a bootstrapped baseline is byte-identical in shape
        # to a committed one, which `end-of-file-fixer` would otherwise rewrite.
        _checksum_file_for(target).write_text(_json.dumps(checksums, indent=2) + "\n")
        _ml_logger.info("Model checksums recorded for %s: %d files", target, len(checksums))
    except Exception as exc:
        _ml_logger.warning("Could not record model checksums: %s", exc)


@_dataclass(frozen=True)
class ArtifactLoad:
    """The outcome of loading one model artifact, with the three failures kept apart.

    `_try_load` returned ``None`` for all of them, and one caller could not
    afford the ambiguity: `_load_from_registry` checks ``exists()`` itself
    before loading, so a ``None`` there means refused or unreadable — never
    absent — and it returned ``(None, "")``, which is also what "no registry
    configured" returns. `_load_models` then fell through its priority chain and
    loaded a DIFFERENT model. An integrity refusal on the active model became a
    silent model substitution.

    status is one of:

    ``loaded``      the artifact is here, verified, and unpickled
    ``absent``      no such file
    ``refused``     `_verify_checksum` rejected it — a mismatch, or, in
                    production, a file that arrived unlisted. An integrity
                    event, not a missing file.
    ``unreadable``  it passed integrity and then failed to unpickle. A
                    different problem with a different remedy.
    """

    status: str
    value: _Any | None = None
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "loaded"


def load_artifact(path: _Path) -> ArtifactLoad:
    """Load one model artifact, reporting WHICH way it failed.

    See :class:`ArtifactLoad`. `_try_load` is the older entry point and is kept
    as a thin wrapper over this, so its five call sites keep working unchanged.

    This function deliberately does NOT decide what a caller should do about a
    refusal. Whether an integrity refusal on the active model should halt
    inference or fall through to the next model in the chain is a policy
    question for the owner — see MASTER_OUTSTANDING §A8, which names making the
    distinction available as the half engineering may do without one.
    """
    if not path.exists():
        return ArtifactLoad("absent", None, f"{path.name} is not present")

    if not _verify_checksum(path):
        # _verify_checksum has already logged CRITICAL with the specifics.
        return ArtifactLoad(
            "refused",
            None,
            f"{path.name} failed the integrity check — it exists but was refused, which is not the same as missing",
        )

    try:
        import joblib as _joblib

        return ArtifactLoad("loaded", _joblib.load(path))  # nosec B301 - integrity-checked above
    except Exception as _jl_exc:
        _ml_logger.debug("joblib.load failed for %s (%s) — trying pickle", path.name, _jl_exc)

    try:
        import pickle as _pickle  # nosec B403

        with _Path(path).open("rb") as f:
            return ArtifactLoad("loaded", _pickle.load(f))  # nosec B301 - joblib failed; legacy fallback
    except Exception as exc:
        import sys as _sys

        _ml_logger.critical(
            "CANNOT LOAD MODEL %s: %s\n"
            "  Python version: %s\n"
            "  The artifact passed its integrity check and still could not be\n"
            "  unpickled — usually a pickle protocol mismatch between the Python\n"
            "  that trained it and this runtime.\n"
            "  Production and the retrain workflows both run Python 3.12; an\n"
            "  artifact pickled under anything else is loaded by nothing.\n"
            "  Remediation:\n"
            "    docker compose run --rm app python scripts/resave_models.py\n",
            path.name,
            exc,
            _sys.version.split()[0],
        )
        return ArtifactLoad("unreadable", None, f"{path.name} passed integrity and failed to unpickle: {exc}")


def _try_load(path: _Path) -> _Any | None:
    """Load a model artifact, or return None.

    The older entry point, kept because it has five call sites here. It cannot
    say WHY a load failed — absent, refused and unreadable all arrive as None —
    and that ambiguity had a consequence: see :class:`ArtifactLoad`. Any caller
    that needs to tell them apart should use :func:`load_artifact` instead.
    """
    return load_artifact(path).value


def _load_from_registry() -> "tuple[_Any | None, str]":
    """
    Try to load the active model from registry.json.

    Supports two pkl formats:
    - ``sklearn_estimator``: standard sklearn/XGBoost model → loaded directly.
    - ``stacking_dict``: MTF ensemble dict with keys
      ``base_learners``, ``meta_model``, ``feature_cols``, ``scaler``,
      ``horizon``, ``abstain_threshold`` → wrapped in ``StackingEnsemblePredictor``.

    Returns (model, version_name) or (None, "") on failure.
    """
    registry_path = _saved("registry.json")
    if not registry_path.exists():
        _ml_logger.debug("_load_from_registry: registry.json not found — skipping")
        return None, ""

    try:
        registry = _json.loads(registry_path.read_text())
        active = registry.get("active_version", "")
        if not active:
            return None, ""
        entry = registry.get("versions", {}).get(active)
        if not entry:
            return None, ""

        pkl_file = _Path(entry.get("file", ""))
        if not pkl_file.is_absolute():
            # Resolve relative to repo root (two parents up from ml/saved_models)
            pkl_file = _Path(__file__).parent.parent / pkl_file

        if not pkl_file.exists():
            _ml_logger.warning("_load_from_registry: active model file not found: %s", pkl_file)
            return None, ""

        # Registry selection is not eligibility. Refuse contaminated or
        # otherwise unproven active artifacts before loading bytes; callers
        # must not silently substitute a different model after this refusal.
        try:
            from ml.model_eligibility import active_model_eligibility

            eligibility = active_model_eligibility(
                str(entry.get("symbol") or "XAU_USD"),
                expected_path=pkl_file,
            )
            if not eligibility.allowed:
                _ml_logger.critical(
                    "_load_from_registry: active model %s is ineligible: %s (%s)",
                    active,
                    eligibility.code,
                    eligibility.reason,
                )
                return None, ""
        except Exception as exc:
            _ml_logger.critical("_load_from_registry: eligibility check failed: %s", exc)
            return None, ""

        loaded = load_artifact(pkl_file)
        if not loaded.ok:
            # This used to be `if model is None: return None, ""` — the same
            # value `_load_from_registry` returns when there is no registry at
            # all. `_load_models` then falls through its priority chain and
            # loads a DIFFERENT model, so an integrity refusal on the ACTIVE
            # model became a silent substitution. The fall-through is unchanged
            # (that policy is the owner's — §A8); what changes is that a refusal
            # now says so, at a level an operator sees.
            if loaded.status == "refused":
                _ml_logger.critical(
                    "ACTIVE MODEL REFUSED: %s (%s) failed its integrity check. The model "
                    "chain will now fall through to the next candidate, so inference "
                    "continues on a model that was NOT the one selected in registry.json.",
                    active,
                    pkl_file.name,
                )
            else:
                _ml_logger.error(
                    "Active model %s (%s) could not be loaded: %s — falling through to the "
                    "next candidate in the chain.",
                    active,
                    pkl_file.name,
                    loaded.reason,
                )
            return None, ""
        model = loaded.value

        # ── Unwrap stacking_dict format (MTF ensemble) ────────────────────────
        pkl_format = entry.get("pkl_format", "sklearn_estimator")
        if isinstance(model, dict) and pkl_format == "stacking_dict":
            model = StackingEnsemblePredictor(model)
            _ml_logger.info(
                "_load_from_registry: loaded stacking_dict '%s' from %s",
                active,
                pkl_file.name,
            )
        else:
            _ml_logger.info(
                "_load_from_registry: loaded sklearn_estimator '%s' from %s",
                active,
                pkl_file.name,
            )

        return model, active

    except Exception as exc:
        _ml_logger.warning("_load_from_registry: error loading active version: %s", exc)
        return None, ""


class StackingEnsemblePredictor:
    """
    Wraps the MTF stacking-ensemble pkl dict so it exposes a standard
    sklearn ``predict_proba(X)`` interface compatible with the execution engine.

    The dict produced by ``scripts/retrain_mtf_accuracy.py`` contains:
      base_learners     : list of fitted sklearn estimators
      meta_model        : fitted CalibratedClassifierCV meta-learner
      feature_cols      : list of feature column names (for alignment)
      scaler            : StandardScaler fitted on training data
      horizon           : int — prediction horizon in bars
      abstain_threshold : float — confidence floor for abstain

    Calling ``predict_proba(X)`` returns an (N, 2) array where column 1 is
    P(up) — consistent with the sklearn API consumed by the signal engine.

    Missing feature columns are set to the training mean — 0.0 in *scaled*
    space, applied after the scaler runs. Filling them with 0.0 beforehand
    sent every naturally-scaled feature to ``z = -mean/std``, about -15 sigma
    for a price column, so the model received a confident description of a
    market that has never existed rather than an incomplete one (F145).
    """

    def __init__(self, payload: dict) -> None:
        self._base_learners = payload["base_learners"]
        self._meta = payload["meta_model"]
        self._feature_cols: list[str] = payload.get("feature_cols", [])
        self._scaler = payload.get("scaler")
        self._horizon: int = payload.get("horizon", 5)
        self._abstain_threshold: float = payload.get("abstain_threshold", 0.55)

    # ── sklearn-compatible API ────────────────────────────────────────────────

    def predict_proba(self, X) -> "_Any":
        """Return (N, 2) probability array consistent with sklearn convention."""
        import numpy as np
        import pandas as pd

        imputed = None  # boolean mask of cells with no live value

        if isinstance(X, pd.DataFrame):
            # Work on a copy to avoid mutating caller's DataFrame
            X_in = X.copy()
            if self._feature_cols:
                for col in self._feature_cols:
                    if col not in X_in.columns:
                        X_in[col] = np.nan
                X_in = X_in[self._feature_cols]
            X_in = X_in.replace([np.inf, -np.inf], np.nan)

            # Which cells have no live value. Recorded BEFORE any fill, because
            # what the model must see for them depends on the space it is in.
            imputed = X_in.isna().to_numpy()

            # A finite placeholder so the scaler has numbers to work on. The
            # value is irrelevant: every cell in `imputed` is overwritten after
            # scaling.
            X_in = X_in.fillna(0.0)

            if imputed.any():
                coverage = 1.0 - (imputed.sum() / imputed.size)
                _ml_logger.warning(
                    "StackingEnsemblePredictor: feature coverage %.1f%% — %d of %d cells "
                    "had no live value and were set to the training mean",
                    coverage * 100.0,
                    int(imputed.sum()),
                    int(imputed.size),
                )
        else:
            X_in = X

        if self._scaler is not None:
            try:
                X_in = self._scaler.transform(X_in)
            except Exception as exc:
                # This used to log at DEBUG — off in production — and pass the
                # UNSCALED frame to the base learners. A raw price of 3200 where
                # the model expects a z-score is not a degraded prediction, it
                # is a meaningless one, so refuse instead of guessing (F145).
                _ml_logger.error("StackingEnsemblePredictor: scaler.transform failed: %s", exc)
                raise RuntimeError("feature scaling failed; refusing to predict on an unscaled frame") from exc

            if imputed is not None and imputed.any():
                # 0.0 in scaled space IS the training mean. Filling before the
                # scaler ran instead sent every naturally-scaled feature to
                # z = -mean/std — about -15 sigma for a price column (F145).
                X_in = np.asarray(X_in, dtype=float)
                X_in[imputed] = 0.0

        base_probas = []
        for idx, m in enumerate(self._base_learners):
            try:
                base_probas.append(m.predict_proba(X_in)[:, 1])
            except Exception as exc:
                _ml_logger.warning(
                    "StackingEnsemblePredictor: base_learner[%d] (%s) predict_proba failed: %s "
                    "— substituting 0.5 (neutral)",
                    idx,
                    type(m).__name__,
                    exc,
                )
                n = X_in.shape[0] if hasattr(X_in, "shape") else len(X_in)
                base_probas.append(np.full(n, 0.5))

        meta_X = np.column_stack(base_probas)
        return self._meta.predict_proba(meta_X)

    def predict(self, X) -> "_Any":
        proba = self.predict_proba(X)
        return (proba[:, 1] >= 0.5).astype(int)

    @property
    def horizon(self) -> int:
        return self._horizon

    @property
    def abstain_threshold(self) -> float:
        return self._abstain_threshold

    def __repr__(self) -> str:
        return (
            f"StackingEnsemblePredictor("
            f"n_base={len(self._base_learners)}, "
            f"features={len(self._feature_cols)}, "
            f"horizon={self._horizon})"
        )


def _load_models() -> None:
    """Lazy-load all saved models on first access.

    Priority (highest to lowest):
      1. Registry-active model  — resolved from registry.json ``active_version``
         (currently xgb_horizon5_v1 → advanced_oos.pkl, horizon=5, OOS=59.9%)
      2. advanced_oos.pkl       — hardcoded fallback (same file, backward-compat)
      3. xgb_macro.pkl          — basic macro XGBoost, ~50% OOS
      4. xgb_xauusd.pkl         — baseline XGBoost (no macro)

    FALLBACK WARNING
    ----------------
    If the registry-active model fails to load (version mismatch, missing file,
    import error), the engine falls back to xgb_macro.pkl which has ~50% OOS
    accuracy — no demonstrated edge above chance.  A CRITICAL log is emitted so
    operators can detect silent degradation in log aggregators.

    OOS metadata sidecar
    --------------------
    When advanced_oos.pkl loads successfully, the companion
    advanced_oos_meta.json is read to log the validated OOS accuracy, SE,
    p-value, and period.  This lets operators confirm the loaded model matches
    the expected OOS accuracy without unpickling the full pipeline.
    """
    global _macro_xgb, _macro_rf, _baseline_xgb, _baseline_rf, _model_version

    # ── Priority 1: registry-active model ────────────────────────────────────
    _reg_model, _reg_version = _load_from_registry()
    if _reg_model is not None:
        _macro_xgb = _reg_model
        _model_version = _reg_version
        # Log registry metadata
        try:
            registry = _json.loads((_saved("registry.json")).read_text())
            entry = registry["versions"].get(_reg_version, {})
            _ml_logger.info(
                "Active ML model (registry): %s  oos_acc=%.3f  oos_n=%d  horizon=%d  features=%d",
                _reg_version,
                float(entry.get("oos_accuracy", 0)),
                int(entry.get("oos_n", entry.get("n_trades", 0))),
                int(entry.get("horizon", 1)),
                int(entry.get("feature_count", 0)),
            )
        except Exception as _meta_exc:
            _ml_logger.debug("Registry metadata log failed: %s", _meta_exc)
        return

    # An explicit empty active pointer is a governance refusal, not permission
    # to load a packaged/stale fallback. Keep serving unavailable until an
    # owner-approved eligible artifact is registered and promoted.
    _registry_path = _saved("registry.json")
    if _registry_path.exists():
        try:
            _registry_data = _json.loads(_registry_path.read_text())
            if not _registry_data.get("active_version"):
                _ml_logger.critical(
                    "No eligible active model is registered; refusing all model fallbacks"
                )
                _model_version = ""
                return
        except Exception as exc:
            _ml_logger.critical("Could not verify model registry state: %s", exc)
            _model_version = ""
            return

    # ── Priority 2: advanced OOS model (hardcoded fallback path) ─────────────
    _advanced_oos = _try_load(_saved("advanced_oos.pkl"))
    if _advanced_oos is not None:
        _macro_xgb = _advanced_oos
        _model_version = "advanced_oos_v2"

        _meta_path = _saved("advanced_oos_meta.json")
        if _meta_path.exists():
            try:
                with _Path(_meta_path).open(encoding="utf-8") as _f:
                    _meta = _json.load(_f)
                _oos_acc = _meta.get("oos_accuracy", "?")
                _oos_se = _meta.get("oos_accuracy_se", "?")
                _oos_p = _meta.get("oos_p_value", "?")
                _oos_period = _meta.get("oos_period", "?")
                _n_features = _meta.get("feature_count", "?")
                _trained_at = _meta.get("trained_at", "?")
                _ml_logger.info(
                    "Active ML model: advanced_oos.pkl — OOS acc=%.3f±%.3f  p=%.4f  period=%s  features=%s  trained=%s",
                    _oos_acc,
                    _oos_se,
                    _oos_p,
                    _oos_period,
                    _n_features,
                    _trained_at,
                )
                if isinstance(_oos_acc, float) and _oos_acc < 0.60:
                    _ml_logger.warning(
                        "advanced_oos.pkl OOS accuracy %.3f is below 60%% — "
                        "model may need retraining. Run: "
                        "python ml/train_advanced.py --years 50 --oos-years 8",
                        _oos_acc,
                    )
            except Exception as _exc:
                _ml_logger.info(
                    "Active ML model: advanced_oos.pkl — OOS accuracy (metadata sidecar unreadable: %s)",
                    _exc,
                )
        else:
            _ml_logger.info(
                "Active ML model: advanced_oos.pkl — 59.9%% OOS accuracy (horizon-5, no metadata sidecar)",
            )
        return

    # ── CRITICAL: advanced model unavailable — falling back ──────────────────
    _ml_logger.critical(
        "FALLBACK ACTIVATED: registry-active model and advanced_oos.pkl could not be "
        "loaded from %s. The live signal engine is now running on the basic fallback model "
        "(xgb_macro.pkl, ~50%% OOS accuracy, no demonstrated edge above chance). "
        "Fix: ensure ml/saved_models/registry.json points to a valid model file and "
        "scikit-learn/xgboost versions match the training environment. "
        "Re-run: python ml/train_advanced.py --years 50 --oos-years 8",
        _SAVED,
    )
    try:
        from monitoring.sentry_config import capture_ml_fallback_event

        capture_ml_fallback_event(
            reason=f"registry model not loadable from {_SAVED}",
            fallback_model="xgb_macro.pkl",
            fallback_accuracy=0.503,
        )
    except Exception as _sentry_exc:
        _ml_logger.debug("Sentry capture failed (non-fatal): %s", _sentry_exc)

    try:
        import asyncio as _asyncio

        from notifications.discord_bot import discord_signal_bot

        async def _post_discord_fallback():
            await discord_signal_bot.post_ml_fallback_alert(
                reason=f"advanced_oos.pkl not loadable from {_SAVED}",
                fallback_model="xgb_macro.pkl",
                fallback_accuracy=0.503,
            )

        try:
            loop = _asyncio.get_running_loop()
            if loop.is_running():
                _t = loop.create_task(_post_discord_fallback())
                _t.add_done_callback(lambda _: None)
            else:
                loop.run_until_complete(_post_discord_fallback())
        except RuntimeError:
            _ml_logger.debug("No event loop available — Discord fallback alert skipped")
    except Exception as _discord_exc:
        _ml_logger.debug("Discord alert failed (non-fatal): %s", _discord_exc)

    # ── Priority 3: basic macro XGBoost ──────────────────────────────────────
    _macro_xgb = _try_load(_saved("xgb_macro.pkl"))
    _macro_rf = _try_load(_saved("rf_macro.pkl"))

    # ── Priority 4: baseline models (no macro) ───────────────────────────────
    _baseline_xgb = _try_load(_saved("xgb_xauusd.pkl"))
    _baseline_rf = _try_load(_saved("rf_xauusd.pkl"))

    if _macro_xgb is not None:
        _model_version = "macro_xgb_v1"
        _ml_logger.warning(
            "FALLBACK MODEL ACTIVE: xgb_macro.pkl (65 stationary features, "
            "~50%% OOS accuracy, p>0.05 — no demonstrated edge). "
            "Signals are strategy-only quality. Do not trade live capital.",
        )
    elif _baseline_xgb is not None:
        _model_version = "baseline_xgb_v1"
        _ml_logger.warning(
            "FALLBACK MODEL ACTIVE: xgb_xauusd.pkl (baseline, no macro features, "
            "~49%% OOS accuracy). Signals are strategy-only quality.",
        )
    else:
        _model_version = "none"
        _ml_logger.warning(
            "No trained ML model found in %s — signal engine will use "
            "strategy-only signals (no ML probability enrichment)",
            _SAVED,
        )


def get_active_model() -> _Any | None:
    """
    Return the best available trained model.

    Uses the registry-active model (xgb_horizon5_v1 / mtf_ensemble_v1) when
    available.  Falls back through macro XGBoost → baseline XGBoost → RF.
    Models are loaded lazily on first call and cached for the process lifetime.
    """
    if _macro_xgb is None and _model_version == "none":
        _load_models()
    return _macro_xgb or _baseline_xgb or _macro_rf or _baseline_rf


def get_model_version() -> str:
    """Return the version string of the currently active model."""
    if _model_version == "none":
        _load_models()
    return _model_version


# ── Advanced predictor (122-feature live inference) ───────────────────────────
try:
    from ml.live_inference import get_advanced_predictor
except Exception as _live_inf_exc:
    _ml_logger.warning(
        "ml.live_inference unavailable — advanced predictor disabled: %s",
        _live_inf_exc,
    )

    def get_advanced_predictor():  # type: ignore[misc]
        return None


# ── Inference engine singleton ────────────────────────────────────────────────
try:
    from ml.inference_engine import get_inference_engine
except Exception as _inf_eng_exc:
    _ml_logger.warning(
        "ml.inference_engine unavailable: %s",
        _inf_eng_exc,
    )

    def get_inference_engine():  # type: ignore[misc]
        return None


# ── Online learner singleton ──────────────────────────────────────────────────
try:
    from ml.online_learner import get_online_learner
except Exception as _ol_exc:
    _ml_logger.warning(
        "ml.online_learner unavailable: %s",
        _ol_exc,
    )

    def get_online_learner(symbol: str = "XAUUSD"):  # type: ignore[misc]
        return None


# ── Advanced predictor (AdvancedPredictor singleton) ─────────────────────────
try:
    from ml.advanced_predictor import get_predictor
except Exception as _ap_exc:
    _ml_logger.warning(
        "ml.advanced_predictor unavailable: %s",
        _ap_exc,
    )

    def get_predictor():  # type: ignore[misc]
        return None


__author__ = "HOPEFX Development Team"
__description__ = "Machine learning models for price prediction and signal classification"


def create_ml_router(feature_engineer: "TechnicalFeatureEngineer"):
    """
    Create a FastAPI router for the Machine Learning module.

    Exposes endpoints for feature engineering, model status, and
    (when a trained model is available) price-direction predictions.

    Args:
        feature_engineer: TechnicalFeatureEngineer instance

    Returns:
        FastAPI APIRouter
    """
    from fastapi import APIRouter, HTTPException
    from pydantic import BaseModel

    router = APIRouter(prefix="/api/ml", tags=["Machine Learning"])

    class OHLCVRow(BaseModel):
        open: float
        high: float
        low: float
        close: float
        volume: float

    class FeatureRequest(BaseModel):
        bars: list[OHLCVRow]

    @router.get("/status")
    async def get_status():
        """Return the status and capabilities of the ML module."""
        return {
            "module": "ML Predictions",
            "status": "experimental",
            "feature_engineer": "ready",
            "models": {
                "lstm": "requires training",
                "random_forest": "requires training",
                "ensemble": "requires training",
            },
            "note": ("Set FEATURE_ML_PREDICTIONS=true and provide labelled data to enable live predictions."),
        }

    @router.get("/features/groups")
    async def get_feature_groups():
        """Return the feature groups produced by the feature engineer."""
        return feature_engineer.get_feature_groups()

    @router.post("/features/compute")
    async def compute_features(req: FeatureRequest):
        """
        Compute technical features for a OHLCV bar series.

        Send at least 200 bars to avoid NaN-heavy output.
        """
        import pandas as pd

        if len(req.bars) < 10:
            raise HTTPException(
                status_code=422,
                detail="At least 10 bars are required to compute features.",
            )
        df = pd.DataFrame([b.dict() for b in req.bars])
        try:
            features_df = feature_engineer.create_features(df)
        except Exception as exc:
            _ml_logger.error("Feature engineering failed: %s", exc)
            raise HTTPException(status_code=422, detail="Feature engineering failed — check server logs") from None
        return {
            "rows": len(features_df),
            "feature_count": len(feature_engineer.feature_names),
            "feature_names": feature_engineer.feature_names,
            "sample": features_df.tail(3).to_dict(orient="records"),
        }

    @router.get("/accuracy")
    async def get_accuracy():
        """
        Return accuracy metrics for all trained models.
        Reads from the saved training report if available; returns demo
        metrics otherwise so the frontend always has data to display.
        """
        report_path = _saved("advanced_training_report.json")
        if report_path.exists():
            try:
                with _Path(report_path).open(encoding="utf-8") as f:
                    report = _json.load(f)
                final = report.get("final", {})
                wf = report.get("walkforward", {})
                return {
                    "models": [
                        {
                            "model": "Stacking Ensemble",
                            "accuracy": final.get("accuracy", 0),
                            "auc": final.get("auc", 0),
                            "f1": final.get("f1", 0),
                        },
                        {
                            "model": "Walk-forward (XGBoost+Cal)",
                            "accuracy": wf.get("mean_accuracy", 0),
                            "auc": wf.get("mean_auc", 0),
                            "f1": wf.get("mean_f1", 0),
                        },
                    ],
                    "trained_at": report.get("trained_at"),
                    "sample_count": report.get("sample_count"),
                    "feature_count": report.get("feature_count"),
                    "significant": wf.get("significant", False),
                    "p_value": wf.get("p_value"),
                }
            except Exception as _report_exc:
                _logging.getLogger(__name__).warning(
                    "Failed to read training report: %s",
                    _report_exc,
                )

        # No trained model yet — return honest untrained state.
        # Do NOT return fabricated accuracy numbers here; the frontend
        # must show "not trained" rather than misleading 87% figures.
        return {
            "models": [],
            "trained_at": None,
            "sample_count": None,
            "feature_count": None,
            "significant": False,
            "note": "No trained model found. Run: python ml/train_advanced.py --years 50 --oos-years 3",
        }

    @router.get("/predict/{symbol}")
    async def predict(symbol: str):
        """
        Return the latest ML signal for a symbol.
        Uses the saved stacking ensemble if available.
        """
        # Try to load a cached prediction from the report
        report_path = _saved("advanced_training_report.json")
        if report_path.exists():
            try:
                with _Path(report_path).open(encoding="utf-8") as f:
                    report = _json.load(f)
                acc = report.get("final", {}).get("accuracy", 0.5)
                return {
                    "symbol": symbol,
                    "direction": "long",
                    "confidence": round(acc, 4),
                    "model": "Stacking Ensemble",
                    "note": "Based on last training run — retrain for live signals",
                }
            except Exception as _pred_exc:
                _ml_logger.warning(
                    "Failed to read training report for predict: %s",
                    _pred_exc,
                )

        return {
            "symbol": symbol,
            "direction": "neutral",
            "confidence": 0.5,
            "model": "none",
            "note": "No trained model found — run ml/train_advanced.py",
        }

    @router.get("/models")
    async def list_models():
        """List available trained model files."""
        # The directory this deployment actually serves from, not the packaged
        # one — a /models listing that names files inference never loads is
        # worse than no listing.
        model_dir = _SAVED
        if not model_dir.exists():
            return {"models": []}
        files = [
            {"name": f.name, "size_kb": round(f.stat().st_size / 1024, 1)}
            for f in model_dir.iterdir()
            if f.suffix in {".pkl", ".json", ".h5", ".pt"}
        ]
        return {"models": files, "directory": str(model_dir)}

    @router.get("/health")
    async def get_health():
        """ML health — reports live signal-engine ML availability and model status."""
        try:
            from core.signal_engine import get_signal_engine_status

            engine_status = get_signal_engine_status()
            ml_available = engine_status.get("ml_available", False)
            model_version = engine_status.get("model_version", "none")
        except Exception:
            ml_available = False
            model_version = "unknown"

        # The directory this deployment actually serves from, not the packaged
        # one — a /models listing that names files inference never loads is
        # worse than no listing.
        model_dir = _SAVED
        model_files = []
        if model_dir.exists():
            model_files = [f.name for f in model_dir.iterdir() if f.suffix in {".pkl", ".json"}]

        return {
            "status": "ok" if ml_available else "degraded",
            "ml_available": ml_available,
            "model_version": model_version,
            "module": "ML Predictions",
            "feature_engineer": "ready",
            "saved_models": model_files,
            "note": None if ml_available else "ML package unavailable — signals use StrategyBrain only",
        }

    @router.get("/features")
    async def get_features():
        """Return flat list of feature names produced by the feature engineer."""
        return {
            "feature_names": feature_engineer.feature_names,
            "feature_count": len(feature_engineer.feature_names),
            "groups": feature_engineer.get_feature_groups(),
        }

    @router.post("/retrain")
    async def trigger_retrain(payload: dict = None):
        """
        Trigger an async ML model retrain.  Returns immediately with a job id;
        training runs in a background thread so the HTTP response is not blocked.
        """
        import threading
        import uuid

        job_id = str(uuid.uuid4())

        def _run_retrain():
            try:
                import subprocess
                import sys

                subprocess.run(
                    [sys.executable, "ml/train_advanced.py", "--years", "3", "--oos-years", "1"],
                    capture_output=True,
                    text=True,
                    timeout=3600,
                    check=False,
                )
            except Exception as exc:
                _ml_logger.warning("Background retrain failed: %s", exc)

        t = threading.Thread(target=_run_retrain, daemon=True)
        t.start()
        return {"job_id": job_id, "status": "started", "message": "Retraining started in background"}

    @router.get("/drift/status")
    async def get_drift_status():
        """Return data-drift detection configuration and last known result."""
        from ml.robust_predictor import DriftDetector

        return {
            "status": "ok",
            "detector": "KolmogorovSmirnov",
            "config": {
                "window_size": DriftDetector.__init__.__defaults__[0] if DriftDetector.__init__.__defaults__ else 50,
                "check_every": DriftDetector.__init__.__defaults__[1]
                if DriftDetector.__init__.__defaults__ and len(DriftDetector.__init__.__defaults__) > 1
                else 10,
                "p_threshold": DriftDetector.__init__.__defaults__[2]
                if DriftDetector.__init__.__defaults__ and len(DriftDetector.__init__.__defaults__) > 2
                else 0.05,
            },
            "note": "Drift detector is instantiated per model; no persistent state between requests.",
        }

    @router.get("/signal-filter/stats")
    async def get_signal_filter_stats():
        """Return signal filter pass/block statistics."""
        from ml.signal_filter import get_signal_filter

        sf = get_signal_filter()
        return sf.get_stats()

    @router.get("/sharpe-circuit-breaker/status")
    async def get_sharpe_cb_status():
        """Return current Sharpe circuit breaker state for all tracked model versions."""
        from ml.sharpe_circuit_breaker import get_sharpe_cb

        cb = get_sharpe_cb()
        return cb.get_status()

    @router.get("/rl/status")
    async def get_rl_status():
        """Return RL agent training and deployment status."""
        try:
            model_dir = _Path(__file__).parent / "rl_models"
            models = []
            if model_dir.exists():
                models = [
                    {"name": f.name, "size_kb": round(f.stat().st_size / 1024, 1)}
                    for f in model_dir.iterdir()
                    if f.suffix in {".zip", ".pkl", ".pt", ".h5"}
                ]
            return {
                "status": "ok",
                "agent": "PPO/RLAgent",
                "models": models,
                "model_count": len(models),
            }
        except Exception as exc:
            return {"status": "unavailable", "error": safe_error(exc)}

    @router.post("/rl/train")
    async def trigger_rl_train(payload: dict = None):
        """Trigger RL agent training in a background thread."""
        import asyncio
        import threading
        import uuid

        payload = payload or {}
        job_id = str(uuid.uuid4())

        def _run_rl_train():
            try:
                from ml.rl_agent import RLAgentTrainer

                trainer = RLAgentTrainer()
                asyncio.run(
                    trainer.train(
                        symbol=payload.get("symbol", "XAU_USD"),
                        timeframe=payload.get("timeframe", "H1"),
                        candles=int(payload.get("candles", 2000)),
                        timesteps=int(payload.get("timesteps", 10_000)),
                    )
                )
            except Exception as exc:
                _ml_logger.warning("RL train background job failed: %s", exc)

        threading.Thread(target=_run_rl_train, daemon=True).start()
        return {"job_id": job_id, "status": "started", "message": "RL training started in background"}

    @router.post("/rl/walk-forward")
    async def trigger_rl_walk_forward(payload: dict = None):
        """
        Trigger RL walk-forward evaluation.

        The endpoint fetches candles from the data layer and then runs
        walk_forward_eval() in a background thread so the HTTP call returns
        immediately.  Pass ``symbol`` and ``timeframe`` in the JSON body;
        the data layer supplies the required candle history.
        """
        import threading
        import uuid

        payload = payload or {}
        job_id = str(uuid.uuid4())
        symbol = payload.get("symbol", "XAU_USD")
        timeframe = payload.get("timeframe", "H1")
        n_folds = int(payload.get("n_folds", 5))
        timesteps_per_fold = int(payload.get("timesteps_per_fold", 50_000))

        def _run_wf():
            try:
                from data_feed.oanda_feed import OandaDataFeed
                from ml.rl_agent import walk_forward_eval

                feed = OandaDataFeed()
                candles = feed.fetch_candles(symbol=symbol, timeframe=timeframe, count=5000)
                walk_forward_eval(
                    candles=candles,
                    symbol=symbol,
                    timeframe=timeframe,
                    n_folds=n_folds,
                    timesteps_per_fold=timesteps_per_fold,
                )
            except Exception as exc:
                _ml_logger.warning("RL walk-forward background job failed: %s", exc)

        threading.Thread(target=_run_wf, daemon=True).start()
        return {"job_id": job_id, "status": "started", "message": "Walk-forward evaluation started", "symbol": symbol}

    return router
