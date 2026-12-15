# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/model_registry.py
====================
Versioned model manifest with SHA-256 integrity, promotion gate, and
atomic symlink management.

Responsibilities
----------------
- Maintain a JSON manifest (registry.json) that records every registered
  model version: file path, SHA-256 digest, OOS metrics, and promotion state.
- Enforce a promotion gate: a model may only be promoted to ``"active"``
  when its training data is recent, its OOS accuracy and Sharpe gate pass the
  configured thresholds, and its recorded OOS evaluation beats the
  always-majority baseline of the same window with an AUC lower bound above
  0.5 (``ml/oos_skill.py``).
- Provide an atomic symlink ``ml/saved_models/current.pkl`` that always
  points to the active model, updated via a rename-swap so readers never see
  a broken link. The link is relative, so a committed one survives a clone.
- Compute and verify SHA-256 checksums so corrupted or tampered artifacts
  are detected before serving.

Manifest schema (registry.json)
--------------------------------
{
  "schema_version": 1,
  "active_version": "advanced_oos_v3",
  "versions": {
    "advanced_oos_v3": {
      "name": "advanced_oos_v3",
      "file": "advanced_oos.pkl",
      "sha256": "<hex>",
      "registered_at": "<iso8601>",
      "promoted_at": "<iso8601 | null>",
      "state": "active | staging | retired",
      "oos_accuracy": 0.6635,
      "oos_auc": 0.7108,
      "oos_p_value": 0.0,
      "sharpe_gate_passed": true,
      "n_trades": 1260,
      "sharpe": 1.52,
      "feature_count": 176,
      "notes": ""
    }
  }
}

Promotion gate thresholds (overridable via env)
-----------------------------------------------
REGISTRY_MIN_OOS_ACC   — minimum OOS accuracy (default: 0.60)
REGISTRY_MAX_OOS_PVAL  — maximum OOS p-value  (default: 0.05)
REGISTRY_REQUIRE_SHARPE_GATE — require sharpe_gate_passed=True (default: true)

Usage
-----
    from ml.model_registry import ModelRegistry, get_registry

    reg = get_registry()

    # Register a newly trained model
    version = reg.register(
        name="advanced_oos_v4",
        file_path=Path("ml/saved_models/advanced_oos_v4.pkl"),
        oos_accuracy=0.671,
        oos_auc=0.718,
        oos_p_value=0.0,
        sharpe_gate_passed=True,
        n_trades=1400,
        feature_count=176,
    )

    # Promote to active (runs gate checks)
    reg.promote(version["name"])

    # Verify integrity of the active model before serving
    ok, msg = reg.verify_active()
    if not ok:
        raise RuntimeError(msg)

    # Get path to the active model
    path = reg.active_path()
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import logging
import math
import os
import tempfile
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any, Sequence, SupportsInt, cast

logger = logging.getLogger(__name__)

# ── Paths ─────────────────────────────────────────────────────────────────────
from ml.model_paths import model_dir as _model_dir

_SAVED = _model_dir()
_REPO_ROOT = Path(__file__).resolve().parent.parent
_REGISTRY_FILE = _SAVED / "registry.json"
_SYMLINK_NAME = "current.pkl"
_SCHEMA_VERSION = 1
# ``registry.json`` is the serving authority.  These fields are the minimum
# identity/evaluation claims that must agree when two records name the same
# bytes.  Historical records may retain their original claims, but they must
# never be consumed as serving evidence.
_AUTHORITATIVE_FIELDS = (
    "oos_accuracy",
    "oos_auc",
    "oos_p_value",
    "n_trades",
    "feature_count",
    "symbol",
    "timeframe_s",
    "target_horizon_bars",
)

# ── Promotion gate thresholds ─────────────────────────────────────────────────
_MIN_OOS_ACC: float = float(os.getenv("REGISTRY_MIN_OOS_ACC", "0.60"))
_MAX_OOS_PVAL: float = float(os.getenv("REGISTRY_MAX_OOS_PVAL", "0.05"))
_REQUIRE_SHARPE_GATE: bool = os.getenv("REGISTRY_REQUIRE_SHARPE_GATE", "true").lower() != "false"


# ── State vocabulary ──────────────────────────────────────────────────────────
#
# ONE value names the model that serves inference, and it is the one
# ``ml/verify_model.py`` requires and the shipped registry.json records.
# promote() and rollback() used to write "production", so neither could ever
# leave a registry that verify_model accepts, and every reader that looked for
# "production" did not recognise the model actually serving (A0 dry run).
STATE_ACTIVE = "active"
STATE_STAGING = "staging"
STATE_RETIRED = "retired"
#: Written by promote()/rollback() before 2026-09-24. Readers that must act on
#: the serving model (retire it, list it, avoid double-serving) accept it; no
#: writer produces it, and ``ml/verify_model.py`` still refuses it.
LEGACY_ACTIVE_STATES: frozenset[str] = frozenset({"production"})


#: (pointer, state) refusals already logged in this process — see active_version().
_REFUSED_POINTERS_LOGGED: set[tuple[str | None, object]] = set()


def serving_mode() -> str:
    """`paper` unless this process has been told to trade live.

    The registry's paper substitute is allowed only in paper mode. Live is
    opt-in on both flags the platform already reads, so an unset environment
    resolves to paper — the same default every other trading gate takes.
    """
    for flag in ("LIVE_TRADING_ENABLED", "FEATURE_LIVE_TRADING"):
        if os.getenv(flag, "").strip().lower() == "true":
            return "live"
    return "paper"


def is_active_state(state: object) -> bool:
    """True when *state* marks the serving model, in current or legacy vocabulary."""
    return state == STATE_ACTIVE or state in LEGACY_ACTIVE_STATES


def resolve_target_horizon_bars(entry: dict[str, Any] | None) -> int | None:
    """Resolve one unambiguous positive target horizon from registry provenance."""
    if not isinstance(entry, dict):
        return None
    values: list[int] = []
    for key in ("target_horizon_bars", "horizon", "hold_period_bars"):
        raw = entry.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        try:
            numeric = float(raw)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(numeric) or numeric <= 0 or not numeric.is_integer():
            return None
        values.append(int(numeric))
    if not values or len(set(values)) != 1:
        return None
    return values[0]


class StaleTrainingDataError(RuntimeError, ValueError):
    """Promotion refused: the candidate's training data is missing a
    ``data_end`` or ends more than ``MODEL_MAX_AGE_DAYS`` ago.

    Subclasses both ``RuntimeError`` (what existing promote callers such as
    :meth:`ModelRegistry.bootstrap_from_meta` already catch) and ``ValueError``
    (what the A0 plan specifies), so neither kind of caller is bypassed.
    """


class NoSkillOverBaseRateError(RuntimeError, ValueError):
    """Promotion refused: the candidate's recorded OOS evaluation does not show
    skill over the base rate of its own window.

    Raised when OOS accuracy is not strictly above the always-majority baseline
    on the same window, when the lower 95% bound on OOS AUC is not above 0.5,
    or when either measurement is missing (fail closed). The rule itself lives
    in :func:`ml.oos_skill.skill_over_base_rate_check`. Subclasses
    ``RuntimeError`` and ``ValueError`` for the same reason as
    :class:`StaleTrainingDataError`.
    """


def _max_model_age_days() -> int:
    """The same limit the runtime staleness gate reads; read at call time."""
    return int(os.getenv("MODEL_MAX_AGE_DAYS", "30"))


def _positive_whole_number(raw: object) -> int | None:
    """Preserve a declared bar count or duration without truncating it."""
    if isinstance(raw, bool):
        return None
    try:
        parsed = int(cast(SupportsInt, raw))
        if not isinstance(raw, str) and raw != parsed:
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if parsed > 0 else None


def _canonical_symbol(value: object) -> str:
    """Normalize documented symbol punctuation without accepting Unicode lookalikes."""
    return "".join(char for char in str(value or "").upper() if char.isascii() and char.isalnum())


def _entry_symbols(entry: dict[str, Any]) -> set[str]:
    """Return canonical instrument identities explicitly declared by an entry."""
    values: list[object] = []
    if entry.get("symbol"):
        values.append(entry["symbol"])
    symbols = entry.get("symbols")
    if isinstance(symbols, (list, tuple, set)):
        values.extend(symbols)
    return {canonical for value in values if (canonical := _canonical_symbol(value))}


# ── SHA-256 helper ────────────────────────────────────────────────────────────


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    """Return the hex SHA-256 digest of *path* (streaming, 1 MiB chunks)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


# ── ModelRegistry ─────────────────────────────────────────────────────────────


#: The promotion gate's Sharpe requirement, mirrored here so a correction cannot
#: invent a friendlier one. `ml.verify_model` enforces the same two numbers.
_SHARPE_GATE_MIN = 1.0
_SHARPE_GATE_MAX_SE = 0.10

#: Prefix of every ``verify`` message whose bytes differ from the recorded digest.
#: Callers that must fail closed on tampering test for this, not for a message
#: fragment they might not match.
CHECKSUM_MISMATCH_MARKER = "SHA-256 MISMATCH"


class ModelRegistry:
    """
    Versioned model manifest with SHA-256 integrity and promotion gate.

    Thread-safety: manifest reads/writes are protected by a file-level
    write (atomic rename).  Concurrent readers always see a consistent
    snapshot because JSON is written to a temp file then renamed.
    """

    def __init__(self, registry_path: Path | None = None) -> None:
        self._path = registry_path or _REGISTRY_FILE
        self._path.parent.mkdir(parents=True, exist_ok=True)

    # ── Manifest I/O ──────────────────────────────────────────────────────────

    def _load(self) -> dict[str, Any]:
        """Load the manifest from disk, returning an empty skeleton if absent."""
        if not self._path.exists():
            return {
                "schema_version": _SCHEMA_VERSION,
                "active_version": None,
                "versions": {},
            }
        try:
            data = json.loads(self._path.read_text())
            # Migrate older manifests that lack schema_version
            data.setdefault("schema_version", _SCHEMA_VERSION)
            data.setdefault("active_version", None)
            data.setdefault("versions", {})
            return data
        except Exception as exc:
            logger.error("ModelRegistry: manifest read error: %s", exc)
            return {
                "schema_version": _SCHEMA_VERSION,
                "active_version": None,
                "versions": {},
            }

    def _save(self, manifest: dict[str, Any]) -> None:
        """Atomically write the manifest via a temp-file rename."""
        tmp_fd, tmp_path = tempfile.mkstemp(dir=self._path.parent, prefix=".registry_tmp_", suffix=".json")
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                json.dump(manifest, fh, indent=2)
            Path(tmp_path).replace(self._path)
        except Exception:  # nosec B110 — cleanup temp file before re-raise
            with contextlib.suppress(OSError):
                Path(tmp_path).unlink()
            raise

    # ── Registration ──────────────────────────────────────────────────────────

    def register(
        self,
        name: str,
        file_path: Path,
        oos_accuracy: float = 0.0,
        oos_auc: float = 0.0,
        oos_p_value: float = 1.0,
        sharpe_gate_passed: bool = False,
        n_trades: int | None = None,
        feature_count: int = 0,
        notes: str = "",
        state: str = STATE_STAGING,
        data_end: str | None = None,
        sharpe: float | None = None,
        oos_majority_baseline_accuracy: float | None = None,
        oos_auc_ci_low: float | None = None,
        oos_balanced_accuracy: float | None = None,
        oos_base_rate: float | None = None,
        symbol: str | None = None,
        symbols: list[str] | tuple[str, ...] | None = None,
        timeframe_s: int | None = None,
        target_horizon_bars: int | None = None,
        trade_evidence_path: Path | None = None,
    ) -> dict[str, Any]:
        """
        Register a model artifact in the manifest.

        Computes the SHA-256 digest of *file_path* and stores the entry
        with ``state="staging"`` by default.  Call :meth:`promote` to
        advance to production.

        Parameters
        ----------
        name          : Unique version identifier (e.g. "advanced_oos_v4").
        file_path     : Absolute or relative path to the .pkl artifact.
        oos_accuracy  : Out-of-sample accuracy from training report.
        oos_auc       : Out-of-sample AUC-ROC.
        oos_p_value   : Binomial p-value (lower is better).
        sharpe_gate_passed : Whether the Sharpe SE gate passed.
        n_trades      : Number of OOS trades used for Sharpe gate.
        feature_count : Number of features the model expects.
        notes         : Free-text annotation.
        state         : Initial state — "staging" or "retired".
        data_end      : ISO date of the last bar in the training data. Required
                        (and must be within MODEL_MAX_AGE_DAYS) for
                        :meth:`promote`; ``trained_at`` alone says when the
                        fit ran, not what market window it learned from.
        sharpe        : OOS Sharpe ratio. ``ml/verify_model.py`` refuses an
                        active model without one >= 1.0, so an entry
                        registered without it can never pass that check.
        oos_majority_baseline_accuracy : Accuracy of always predicting the
                        majority class of the SAME OOS window
                        (``ml.oos_skill.oos_skill_metrics``). Required for
                        :meth:`promote`; ``oos_accuracy`` must be above it.
        oos_auc_ci_low : Lower 95% bound on OOS AUC (moving-block bootstrap).
                        Required for :meth:`promote`; must be above 0.5.
        oos_balanced_accuracy, oos_base_rate : Recorded for the reader.
        timeframe_s   : Bar duration in seconds used by this model.
        target_horizon_bars : Number of bars ahead used by its target.

        Returns
        -------
        The version entry dict as stored in the manifest.

        Raises
        ------
        FileNotFoundError : If *file_path* does not exist.
        ValueError        : If *name* is empty or *state* is invalid.
        """
        if not name:
            raise ValueError("name must be a non-empty string")
        if state not in (STATE_STAGING, STATE_RETIRED):
            raise ValueError("state must be 'staging' or 'retired' on registration")
        if not isinstance(sharpe_gate_passed, bool):
            raise ValueError("sharpe_gate_passed must be a boolean")

        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"Model artifact not found: {file_path}")

        logger.info("ModelRegistry: computing SHA-256 for %s …", file_path.name)
        digest = sha256_file(file_path)

        entry: dict[str, Any] = {
            "name": name,
            "file": str(file_path),
            "sha256": digest,
            "registered_at": datetime.now(UTC).isoformat(),
            "promoted_at": None,
            "state": state,
            "oos_accuracy": round(float(oos_accuracy), 6),
            "oos_auc": round(float(oos_auc), 6),
            "oos_p_value": round(float(oos_p_value), 8),
            "sharpe_gate_passed": sharpe_gate_passed,
            "n_trades": int(n_trades) if n_trades is not None else None,
            "feature_count": int(feature_count),
            "notes": notes,
            "data_end": data_end,
        }
        if sharpe is not None:
            entry["sharpe"] = round(float(sharpe), 6)

        declared_symbols: list[str] = []
        if symbol is not None and str(symbol).strip():
            declared_symbols.append(str(symbol).strip())
        if symbols is not None:
            declared_symbols.extend(str(value).strip() for value in symbols if str(value).strip())
        if declared_symbols:
            unique_symbols = list(dict.fromkeys(declared_symbols))
            if len(unique_symbols) == 1:
                entry["symbol"] = unique_symbols[0]
            else:
                entry["symbols"] = unique_symbols

        if timeframe_s is not None:
            parsed_timeframe = _positive_whole_number(timeframe_s)
            if parsed_timeframe is None:
                raise ValueError("timeframe_s must be a positive whole number of seconds")
            entry["timeframe_s"] = parsed_timeframe
        if target_horizon_bars is not None:
            parsed_horizon = _positive_whole_number(target_horizon_bars)
            if parsed_horizon is None:
                raise ValueError("target_horizon_bars must be a positive whole number")
            entry["target_horizon_bars"] = parsed_horizon
        if trade_evidence_path is not None:
            evidence_path = Path(trade_evidence_path)
            if evidence_path.is_symlink():
                raise ValueError("trade_evidence_path must not be a symlink")
            resolved_evidence = evidence_path.resolve()
            if resolved_evidence.parent != file_path.resolve().parent:
                raise ValueError("trade_evidence_path must be beside the registered artifact")
            entry["trade_evidence_file"] = str(resolved_evidence)

        # Absent stays absent: the promotion gate reads a missing value as
        # "not measured" and refuses, where a 0.0 default would read as a
        # measurement. Same 6-dp rounding as oos_accuracy, so a tie stays a tie.
        for key, value in (
            ("oos_majority_baseline_accuracy", oos_majority_baseline_accuracy),
            ("oos_auc_ci_low", oos_auc_ci_low),
            ("oos_balanced_accuracy", oos_balanced_accuracy),
            ("oos_base_rate", oos_base_rate),
        ):
            if value is not None:
                entry[key] = round(float(value), 6)

        manifest = self._load()
        if name in manifest["versions"]:
            raise ValueError(f"Model version '{name}' is already registered; register a new candidate identity")
        manifest["versions"][name] = entry
        self._save(manifest)

        logger.info(
            "ModelRegistry: registered %s  sha256=%s…  state=%s",
            name,
            digest[:12],
            state,
        )
        return entry

    # ── Promotion gate ────────────────────────────────────────────────────────

    def _gate_check(self, entry: dict[str, Any]) -> tuple[bool, str]:
        """
        Evaluate promotion gate for *entry*.

        Returns (passed, reason).  All three sub-checks must pass:
          1. OOS accuracy >= _MIN_OOS_ACC
          2. OOS p-value  <  _MAX_OOS_PVAL
          3. sharpe_gate_passed == True  (when _REQUIRE_SHARPE_GATE)
        """
        if not math.isfinite(_MIN_OOS_ACC) or not 0.0 <= _MIN_OOS_ACC <= 1.0:
            return False, "OOS accuracy threshold is outside the finite [0, 1] range"
        if not math.isfinite(_MAX_OOS_PVAL) or not 0.0 <= _MAX_OOS_PVAL <= 1.0:
            return False, "OOS p-value threshold is outside the finite [0, 1] range"
        raw_acc = entry.get("oos_accuracy")
        raw_pval = entry.get("oos_p_value")
        raw_sharpe = entry.get("sharpe_gate_passed", False)
        if (
            isinstance(raw_acc, bool)
            or not isinstance(raw_acc, int | float)
            or not math.isfinite(raw_acc)
            or not 0.0 <= raw_acc <= 1.0
        ):
            return False, "OOS accuracy is missing or outside the finite [0, 1] range"
        if (
            isinstance(raw_pval, bool)
            or not isinstance(raw_pval, int | float)
            or not math.isfinite(raw_pval)
            or not 0.0 <= raw_pval <= 1.0
        ):
            return False, "OOS p-value is missing or outside the finite [0, 1] range"
        if not isinstance(raw_sharpe, bool):
            return False, "Sharpe gate verdict must be a boolean"
        acc = float(raw_acc)
        pval = float(raw_pval)
        sharpe_ok = raw_sharpe

        if acc < _MIN_OOS_ACC:
            return False, (
                f"OOS accuracy {acc:.4f} < threshold {_MIN_OOS_ACC:.4f}. "
                "Retrain with more data or tune hyperparameters."
            )
        if pval >= _MAX_OOS_PVAL:
            return False, (
                f"OOS p-value {pval:.6f} >= threshold {_MAX_OOS_PVAL:.4f}. Result is not statistically significant."
            )
        if _REQUIRE_SHARPE_GATE and not sharpe_ok:
            return False, ("Sharpe gate not passed. Run multi-symbol backtest with N >= 600 trades.")
        return True, (f"Gate passed: acc={acc:.4f}, p={pval:.6f}, sharpe_ok={sharpe_ok}")

    @staticmethod
    def _serving_provenance_check(entry: dict[str, Any]) -> tuple[bool, str]:
        """Require enough provenance to know what an active artifact may score."""
        declared: list[str] = []
        symbol = entry.get("symbol")
        if isinstance(symbol, str) and symbol.strip():
            declared.append(symbol.strip())
        symbols = entry.get("symbols")
        if isinstance(symbols, (list, tuple, set)):
            declared.extend(str(value).strip() for value in symbols if str(value).strip())
        if not declared:
            return False, "instrument contract missing (no symbol/symbols recorded)"

        timeframe_s = _positive_whole_number(entry.get("timeframe_s"))
        if timeframe_s is None:
            return False, "timeframe contract missing or invalid"

        horizon = resolve_target_horizon_bars(entry)
        if horizon is None:
            return False, "target horizon missing, invalid, or contradictory"

        return True, (
            f"serving provenance recorded: instruments={list(dict.fromkeys(declared))}, "
            f"timeframe_s={timeframe_s}, target_horizon_bars={horizon}"
        )

    @staticmethod
    def _base_rate_skill_check(entry: dict[str, Any]) -> tuple[bool, str]:
        """Refuse a candidate that does not beat the base rate of its own window.

        ``_gate_check`` compares against absolute numbers (accuracy >= 0.60,
        binomial p against 0.5). On a window that is 65% up, always-up scores
        0.65 and clears both, so they cannot tell skill from a base-rate shift
        (A0: the incumbent's 0.5734 was below always-up on clean data). This
        compares the candidate with the always-majority predictor on the same
        OOS window and requires an AUC confidence bound above 0.5. Missing
        metrics refuse: fail closed.
        """
        from ml.oos_skill import skill_over_base_rate_check

        return skill_over_base_rate_check(entry)

    @staticmethod
    def _data_recency_check(entry: dict[str, Any]) -> tuple[bool, str]:
        """Refuse a candidate whose training data is unknown or too old.

        A model retrained today on data ending months ago gets a fresh
        ``trained_at`` and would clear the runtime age gate while having
        learned nothing newer than the model it replaces (A0 / MODEL-AGE-IS-MTIME).
        Missing or unparseable ``data_end`` refuses: fail closed.
        """
        limit = _max_model_age_days()
        raw = entry.get("data_end")
        if not raw:
            return False, (
                f"training data ends unknown (no data_end recorded) — cannot show it is within MODEL_MAX_AGE_DAYS ({limit})"
            )
        try:
            end = datetime.fromisoformat(str(raw)).date()
        except ValueError:
            return False, f"training data ends {raw!r}, which is not an ISO date"
        age = (datetime.now(UTC).date() - end).days
        if age < 0:
            return False, f"training data ends {end.isoformat()} in the future; recency cannot be proven"
        if age > limit:
            return False, f"training data ends {end.isoformat()}, {age} days old > MODEL_MAX_AGE_DAYS ({limit})"
        return True, f"training data ends {end.isoformat()}, {age} days old"

    def _pnl_reconciliation_check(self) -> tuple[bool, str]:
        """
        Check the P&L reconciliation gate from the persisted snapshot.

        Reads data/pnl_reconciliation.json written by PnLReconciler.reconcile().
        Blocks promotion when:
          - No fresh snapshot exists (broker has never been reconciled).
          - The snapshot shows divergence beyond tolerance.
          - Fewer than PNL_RECON_MIN_TRADES confirmed fills exist.

        This check is synchronous and reads only from disk — it does not
        make any broker API calls.  Run ``PnLReconciler.reconcile(broker)``
        before calling promote() to refresh the snapshot.

        Returns (passed, reason).
        """
        try:
            from ml.pnl_reconciler import get_reconciler

            result = get_reconciler().check_gate()
            return result.gate_passed, result.reason
        except Exception as exc:
            logger.warning("ModelRegistry: P&L reconciliation check failed: %s", exc)
            return False, f"P&L reconciliation gate unavailable: {exc}"

    def _preflight_promotion(self, name: str, entry: dict[str, Any]) -> Path:
        """Run every serving promotion gate without mutating registry state."""
        fresh, fresh_reason = self._data_recency_check(entry)
        if not fresh:
            raise StaleTrainingDataError(f"Promotion gate BLOCKED for '{name}': {fresh_reason}")

        provenance_ok, provenance_reason = self._serving_provenance_check(entry)
        if not provenance_ok:
            raise RuntimeError(f"Promotion gate BLOCKED for '{name}': serving provenance: {provenance_reason}")

        passed, reason = self._gate_check(entry)
        if not passed:
            raise RuntimeError(f"Promotion gate BLOCKED for '{name}': {reason}")

        skilled, skill_reason = self._base_rate_skill_check(entry)
        if not skilled:
            raise NoSkillOverBaseRateError(f"Promotion gate BLOCKED for '{name}': {skill_reason}")

        pnl_passed, pnl_reason = self._pnl_reconciliation_check()
        if not pnl_passed:
            raise RuntimeError(f"Promotion gate BLOCKED for '{name}': {pnl_reason}")

        artifact = self._require_artifact(name, entry)
        if sha256_file(artifact) != entry.get("sha256"):
            raise RuntimeError(f"Promotion gate BLOCKED for '{name}': model artifact checksum has changed")

        evidence_value = entry.get("trade_evidence_file")
        evidence_path = Path(str(evidence_value)) if evidence_value else self._path.parent / "trade_evidence.json"
        if evidence_path.is_symlink() or not evidence_path.is_file():
            raise RuntimeError(
                f"Promotion gate BLOCKED for '{name}': candidate-bound trade evidence is absent or symlinked"
            )
        if evidence_value and evidence_path.resolve().parent != artifact.resolve().parent:
            raise RuntimeError(f"Promotion gate BLOCKED for '{name}': trade evidence is not beside its artifact")

        from ml.verify_model import validate_trade_evidence

        declared_symbols = _entry_symbols(entry)
        expected_symbol = next(iter(declared_symbols)) if len(declared_symbols) == 1 else None
        verified, evidence_reason, metrics = validate_trade_evidence(
            evidence_path,
            entry.get("sha256", ""),
            expected_symbol=expected_symbol,
        )
        if not verified:
            raise RuntimeError(f"Promotion gate BLOCKED for '{name}': {evidence_reason}")

        claimed_n = entry.get("n_trades")
        claimed_sharpe = entry.get("sharpe")
        try:
            sharpe_matches = claimed_sharpe is not None and math.isclose(
                float(claimed_sharpe), metrics["sharpe"], rel_tol=0.005, abs_tol=0.005
            )
        except (TypeError, ValueError, OverflowError):
            sharpe_matches = False
        if claimed_n != metrics["n_trades"] or not sharpe_matches:
            raise RuntimeError(
                f"Promotion gate BLOCKED for '{name}': reported trade count/Sharpe disagrees with verified evidence"
            )
        return artifact

    @contextlib.contextmanager
    def _promotion_lock(self):
        """Serialize promotions across threads and processes sharing this registry."""
        lock_path = self._path.parent / ".model_registry.promotion.lock"
        try:
            import fcntl
        except ImportError as exc:
            raise RuntimeError("model promotion requires a platform with advisory file locking") from exc

        with lock_path.open("a+b") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _capture_symlink(self) -> tuple[bool, str | None]:
        """Capture the exact legacy serving link before a pointer transition."""
        symlink = self._path.parent / _SYMLINK_NAME
        if symlink.is_symlink():
            return True, os.readlink(symlink)
        if symlink.exists():
            raise RuntimeError(f"refusing promotion because {symlink} exists but is not a symlink")
        return False, None

    def _restore_symlink(self, snapshot: tuple[bool, str | None]) -> None:
        """Restore the prior legacy link after a failed pointer transition."""
        existed, target = snapshot
        symlink = self._path.parent / _SYMLINK_NAME
        if not existed:
            if symlink.is_symlink():
                symlink.unlink()
            return
        if target is None:
            raise RuntimeError("prior serving symlink snapshot has no target")
        temp_link = self._path.parent / f".current_restore_{os.getpid()}.pkl"
        if temp_link.exists() or temp_link.is_symlink():
            temp_link.unlink()
        temp_link.symlink_to(target)
        temp_link.replace(symlink)

    def _save_with_pointer(self, old_manifest: dict[str, Any], new_manifest: dict[str, Any], artifact: Path) -> None:
        """Commit manifest and legacy pointer, restoring both on pointer failure."""
        symlink_snapshot = self._capture_symlink()
        self._save(new_manifest)
        try:
            self._update_symlink(artifact)
        except Exception as exc:
            try:
                self._save(old_manifest)
                self._restore_symlink(symlink_snapshot)
            except Exception as rollback_exc:
                logger.critical(
                    "ModelRegistry: promotion pointer failed and rollback was incomplete: %s",
                    rollback_exc,
                )
                raise RuntimeError(
                    f"promotion pointer failed ({exc}); registry/pointer rollback failed ({rollback_exc})"
                ) from exc
            raise RuntimeError(f"promotion pointer update failed; prior registry and pointer restored: {exc}") from exc

    def promote(self, name: str) -> dict[str, Any]:
        """Promote one legacy single-model candidate; bundle registries require promote_bundle()."""
        with self._promotion_lock():
            return self._promote_locked(name)

    def _promote_locked(self, name: str) -> dict[str, Any]:
        """
        Promote *name* to the active (serving) state.

        Runs the mandatory promotion gates in order.  All must pass:

        Gate 0 — Training-data recency (``_data_recency_check``):
          ``data_end`` within MODEL_MAX_AGE_DAYS → else StaleTrainingDataError.

        Gate 0b — Serving provenance (``_serving_provenance_check``):
          - at least one explicit instrument symbol
          - positive timeframe_s
          - one unambiguous positive target horizon

        Gate 1 — Statistical quality (``_gate_check``):
          - OOS accuracy >= REGISTRY_MIN_OOS_ACC (default 0.60)
          - OOS p-value  <  REGISTRY_MAX_OOS_PVAL (default 0.05)
          - sharpe_gate_passed == True (when REGISTRY_REQUIRE_SHARPE_GATE)

        Gate 1b — Skill over the base rate (``_base_rate_skill_check``):
          - oos_accuracy > oos_majority_baseline_accuracy (same OOS window)
          - oos_auc_ci_low > 0.5 (95% moving-block bootstrap bound)
          - either missing → NoSkillOverBaseRateError (fail closed)

        Gate 2 — P&L reconciliation (``_pnl_reconciliation_check``):
          - Reads the persisted snapshot from ``data/pnl_reconciliation.json``
            written by ``PnLReconciler.reconcile(broker)``.
          - Blocks when ledger P&L diverges from broker P&L beyond tolerance,
            when fewer than PNL_RECON_MIN_TRADES fills exist, or when no
            fresh snapshot is available.
          - Call ``await PnLReconciler().reconcile(broker)`` before promoting
            to refresh the snapshot.

        On success:
          - Sets ``state="active"`` and ``promoted_at`` in the manifest.
          - Atomically updates the ``current.pkl`` symlink to point at the
            model's artifact file.
          - Retires the previously active version (sets state="retired").

        Parameters
        ----------
        name : Version name to promote.

        Returns
        -------
        The updated version entry.

        Raises
        ------
        KeyError    : If *name* is not in the registry.
        RuntimeError: If a promotion gate fails (StaleTrainingDataError and
                      NoSkillOverBaseRateError are both RuntimeErrors).
        FileNotFoundError: If the artifact the entry names does not exist.
        """
        manifest = self._load()
        if manifest.get("active_models"):
            raise RuntimeError("single-model promotion is disabled for bundle registries; use promote_bundle()")
        if name not in manifest["versions"]:
            raise KeyError(f"Version '{name}' not found in registry")

        entry = manifest["versions"][name]
        artifact = self._preflight_promotion(name, entry)
        old_manifest = json.loads(json.dumps(manifest))

        # Retire the currently serving model
        prev_active = manifest.get("active_version")
        if prev_active and prev_active != name:
            prev = manifest["versions"].get(prev_active)
            if prev and is_active_state(prev.get("state")):
                prev["state"] = STATE_RETIRED
                logger.info(
                    "ModelRegistry: retired previous active model '%s'",
                    prev_active,
                )

        # Promote
        now = datetime.now(UTC).isoformat()
        entry["state"] = STATE_ACTIVE
        entry["promoted_at"] = now
        manifest["active_version"] = name
        self._save_with_pointer(old_manifest, manifest, artifact)

        logger.info(
            "ModelRegistry: promoted '%s' to active  sha256=%s…",
            name,
            entry["sha256"][:12],
        )

        # Notify the live performance monitor so it starts tracking the new version
        try:
            from ml.performance_monitor import get_monitor

            get_monitor().on_model_promoted(
                new_version=name,
                previous_version=prev_active,
            )
        except Exception as _mon_exc:
            logger.debug("ModelRegistry: performance monitor notify failed: %s", _mon_exc)

        return entry

    def promote_bundle(
        self,
        candidate_names: Sequence[str],
        *,
        expected_symbols: Sequence[str],
    ) -> dict[str, dict[str, Any]]:
        """Atomically activate one fully validated candidate per expected symbol.

        Every candidate is preflighted before any registry or serving pointer is
        changed. Bundle manifests retain ``active_version`` as the XAUUSD
        compatibility pointer while ``active_models`` is authoritative for
        symbol-specific inference.
        """
        with self._promotion_lock():
            return self._promote_bundle_locked(candidate_names, expected_symbols=expected_symbols)

    def _promote_bundle_locked(
        self,
        candidate_names: Sequence[str],
        *,
        expected_symbols: Sequence[str],
    ) -> dict[str, dict[str, Any]]:
        if isinstance(candidate_names, (str, bytes)) or isinstance(expected_symbols, (str, bytes)):
            raise RuntimeError("Promotion gate BLOCKED: candidate names and expected symbols must be sequences")
        names = list(candidate_names)
        symbols = list(expected_symbols)
        canonical_symbols = [_canonical_symbol(symbol) for symbol in symbols]
        if (
            not names
            or len(names) != len(symbols)
            or len(set(names)) != len(names)
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or any(not symbol for symbol in canonical_symbols)
            or len(set(canonical_symbols)) != len(canonical_symbols)
            or "XAUUSD" not in canonical_symbols
        ):
            raise RuntimeError(
                "Promotion gate BLOCKED: bundle symbol set must be unique and candidate names unique, "
                "including XAUUSD for the legacy serving pointer"
            )

        manifest = self._load()
        versions = manifest.get("versions")
        if not isinstance(versions, dict):
            raise RuntimeError("Promotion gate BLOCKED: registry versions are unreadable")

        expected_by_canonical = dict(zip(canonical_symbols, symbols, strict=True))
        candidate_by_symbol: dict[str, str] = {}
        artifacts: dict[str, Path] = {}
        digests: set[str] = set()
        for name in names:
            entry = versions.get(name)
            if not isinstance(entry, dict):
                raise KeyError(f"Version '{name}' not found in registry")
            if entry.get("state") != STATE_STAGING:
                raise RuntimeError(f"Promotion gate BLOCKED for '{name}': candidate is not in staging state")
            declared = _entry_symbols(entry)
            if len(declared) != 1:
                raise RuntimeError(
                    f"Promotion gate BLOCKED for '{name}': bundle candidates must declare exactly one symbol"
                )
            symbol = next(iter(declared))
            if symbol not in expected_by_canonical:
                raise RuntimeError(f"Promotion gate BLOCKED for '{name}': symbol set differs from requested bundle")
            if symbol in candidate_by_symbol:
                raise RuntimeError(f"Promotion gate BLOCKED: more than one candidate declares {symbol}")
            candidate_by_symbol[symbol] = name
            artifacts[name] = self._preflight_promotion(name, entry)
            digest = str(entry.get("sha256") or "").lower()
            if digest in digests:
                raise RuntimeError("Promotion gate BLOCKED: candidates share an artifact digest")
            digests.add(digest)

        if set(candidate_by_symbol) != set(canonical_symbols):
            raise RuntimeError(
                "Promotion gate BLOCKED: candidate symbol set is incomplete or does not match expected symbol set"
            )

        xau_name = candidate_by_symbol["XAUUSD"]
        old_manifest = json.loads(json.dumps(manifest))
        now = datetime.now(UTC).isoformat()
        active_models = {symbol: candidate_by_symbol[canonical] for canonical, symbol in expected_by_canonical.items()}
        previously_active = set()  # type: ignore[var-annotated]
        prior_mapping = manifest.get("active_models")
        if isinstance(prior_mapping, dict):
            previously_active.update(name for name in prior_mapping.values() if isinstance(name, str))
        if isinstance(manifest.get("active_version"), str):
            previously_active.add(manifest["active_version"])

        for old_name in previously_active - set(names):
            old_entry = versions.get(old_name)
            if isinstance(old_entry, dict) and is_active_state(old_entry.get("state")):
                old_entry["state"] = STATE_RETIRED
                old_entry["authoritative"] = False

        for name in names:
            entry = versions[name]
            entry["state"] = STATE_ACTIVE
            entry["promoted_at"] = now
            entry["authoritative"] = name == xau_name

        manifest["active_models"] = active_models
        manifest["active_version"] = xau_name
        manifest["authoritative_version"] = xau_name
        self._save_with_pointer(old_manifest, manifest, artifacts[xau_name])

        previous = old_manifest.get("active_version")
        try:
            from ml.performance_monitor import get_monitor

            get_monitor().on_model_promoted(new_version=xau_name, previous_version=previous)
        except Exception as exc:
            logger.error("ModelRegistry: bundle promotion succeeded but monitor notification failed: %s", exc)

        return {name: dict(versions[name]) for name in names}

    def load_model(self, name: str) -> Any:
        """Integrity-check and load a registered artifact for shadow/research use.

        Loading is read-only: it never promotes a version or changes current.pkl.
        The registry entry is the authority for the artifact path, and the exact
        bytes are SHA-256 verified immediately before deserialisation.
        """
        manifest = self._load()
        entry = manifest.get("versions", {}).get(name)
        if not entry:
            raise KeyError(f"Version '{name}' not found in registry")

        # Resolve the exact registered artifact first so a missing file has a
        # distinct fail-closed error and joblib is never reached.
        artifact = self._require_artifact(name, entry)
        # Keep the manifest identity and verified payload in one snapshot. A
        # concurrent path/manifest replacement cannot substitute unverified bytes.
        payload = artifact.read_bytes()
        expected = entry.get("sha256")
        if not expected:
            raise RuntimeError(f"Model load refused for {name!r}: No SHA-256 stored")
        if hashlib.sha256(payload).hexdigest() != expected:
            raise RuntimeError(f"Model load refused for {name!r}: SHA-256 MISMATCH")

        joblib = importlib.import_module("joblib")
        return joblib.load(io.BytesIO(payload))  # nosec B301 - exact buffer SHA-256 verified above

    def _resolve_artifact(self, entry: dict[str, Any]) -> Path:
        """Where the artifact *entry* describes lives on disk.

        ``file`` is the one field :meth:`register` writes, and the only one read
        here. The shipped entries record it relative to the repository root
        (``ml/saved_models/advanced_oos.pkl``), so a bare ``Path(...)`` resolved
        against the working directory named nothing whenever the process was not
        started from the root. Tried in order: absolute as given; the repository
        root; the working directory; the registry's own directory by basename.
        The first that exists wins; if none does, the root-relative path is
        returned so the error names where it was expected.
        """
        raw = Path(str(entry.get("file") or ""))
        if raw.is_absolute():
            return raw
        candidates = [_REPO_ROOT / raw, Path.cwd() / raw, self._path.parent / raw.name]
        for candidate in candidates:
            if raw.name and candidate.exists():
                return candidate
        return candidates[0]

    def _require_artifact(self, name: str, entry: dict[str, Any]) -> Path:
        """Resolve *entry*'s artifact, or refuse before anything is mutated."""
        artifact = self._resolve_artifact(entry)
        if not entry.get("file") or not artifact.exists():
            raise FileNotFoundError(
                f"Version '{name}' names artifact {entry.get('file')!r}, which does not exist "
                f"(looked for {artifact}); current.pkl cannot be pointed at it."
            )
        return artifact

    def _update_symlink(self, target: Path) -> None:
        """
        Atomically update ``current.pkl`` symlink to point at *target*.

        Uses a temp-symlink + rename so readers never see a broken link. The
        link is written RELATIVE to the registry directory: the shipped
        ``current.pkl -> advanced_oos.pkl`` is committed, and an absolute link
        written in one checkout names a path that does not exist after a
        clone, which ``ml/verify_model.py`` then reports as a missing symlink.
        """
        symlink = self._path.parent / _SYMLINK_NAME
        tmp_link = self._path.parent / f".current_tmp_{os.getpid()}.pkl"

        abs_target = target.resolve()
        try:
            link_target: str | Path = os.path.relpath(abs_target, symlink.parent.resolve())
        except ValueError:  # different drive on Windows: no relative form exists
            link_target = abs_target

        try:
            # Remove stale temp link if it exists
            if tmp_link.exists() or tmp_link.is_symlink():
                tmp_link.unlink()
            tmp_link.symlink_to(link_target)
            tmp_link.replace(symlink)
            logger.info("ModelRegistry: symlink %s → %s", symlink.name, abs_target.name)
        except (OSError, NotImplementedError) as exc:
            with contextlib.suppress(OSError):
                if tmp_link.exists() or tmp_link.is_symlink():
                    tmp_link.unlink()
            logger.error("ModelRegistry: symlink update failed; refusing promotion: %s", exc)
            raise RuntimeError(f"serving symlink update failed: {exc}") from exc

    # ── Integrity verification ────────────────────────────────────────────────

    def verify(self, name: str) -> tuple[bool, str]:
        """
        Verify the SHA-256 digest of a registered model version.

        Returns (True, ok_msg) or (False, error_msg).
        """
        manifest = self._load()
        if name not in manifest["versions"]:
            return False, f"Version '{name}' not found in registry"

        entry = manifest["versions"][name]
        artifact = self._resolve_artifact(entry)
        if not artifact.exists():
            return False, f"Artifact missing: {artifact}"

        expected = entry.get("sha256", "")
        if not expected:
            return False, f"No SHA-256 stored for '{name}'"

        actual = sha256_file(artifact)
        if actual != expected:
            return False, (f"{CHECKSUM_MISMATCH_MARKER} for '{name}': expected {expected[:16]}… got {actual[:16]}…")
        if manifest.get("authoritative_version") == name:
            try:
                self.authoritative_entry()
            except (RuntimeError, OSError) as exc:
                return False, str(exc)
        return True, f"Integrity OK: {name}  sha256={actual[:16]}…"

    def authoritative_entry(self) -> dict[str, Any]:
        """Return the sole serving identity, or refuse an ambiguous manifest.

        ``verify()`` proves only that one entry's bytes match its digest.  It
        cannot prove that the metrics and identity belong to those bytes when
        several historical entries point at the same artifact.  The optional
        ``authoritative_version`` marker makes that choice explicit; manifests
        without it retain the legacy single-active behavior for isolated
        callers and tests.  When present, every duplicate record for the same
        digest is compared on the fields that affect evaluation and serving.
        """
        manifest = self._load()
        name = manifest.get("authoritative_version") or manifest.get("active_version")
        if not isinstance(name, str) or not name.strip():
            raise RuntimeError("authoritative model identity is missing")
        entry = manifest.get("versions", {}).get(name)
        if not isinstance(entry, dict):
            raise RuntimeError(f"authoritative model identity {name!r} is not registered")
        if manifest.get("authoritative_version") and entry.get("authoritative") is not True:
            raise RuntimeError(f"authoritative model identity {name!r} is not marked authoritative")

        artifact = self._require_artifact(name, entry)
        expected = entry.get("sha256")
        actual = sha256_file(artifact)
        if not isinstance(expected, str) or actual != expected:
            raise RuntimeError(f"authoritative model identity refused: {CHECKSUM_MISMATCH_MARKER} for {name!r}")

        # A second record for the same bytes is historical evidence only.  It
        # is unsafe if it silently supplies a different metric or serving
        # contract, because a consumer cannot know which claim to use.
        for other_name, other in manifest.get("versions", {}).items():
            if other_name == name or not isinstance(other, dict) or other.get("sha256") != actual:
                continue
            conflicts = {}
            for field in _AUTHORITATIVE_FIELDS:
                left = entry.get(field)
                right = other.get(field)
                if left is not None and right is not None and left != right:
                    conflicts[field] = (left, right)
            if conflicts and other.get("authoritative") is not False:
                raise RuntimeError(
                    f"authoritative model identity refused: {other_name!r} contradicts {name!r} for {sorted(conflicts)}"
                )
        return dict(entry)

    def verify_active(self) -> tuple[bool, str]:
        """Verify the integrity of the currently active model."""
        manifest = self._load()
        active = manifest.get("active_version")
        if not active:
            return False, "No active model in registry"
        try:
            authoritative = self.authoritative_entry()
        except (RuntimeError, OSError) as exc:
            return False, str(exc)
        if authoritative.get("name", active) != active:
            return False, f"authoritative model {authoritative.get('name')} differs from active {active}"
        return self.verify(active)

    def audit_manifest(self) -> dict[str, Any]:
        """Cross-entry consistency check over the whole manifest.

        ``verify()`` answers "do these bytes still hash to what we recorded?"
        one entry at a time, which cannot see a contradiction *between* entries.
        The shipped manifest has one:

            advanced_oos_v1   sha dc7454d8  advanced_oos.pkl  oos_accuracy 0.565
            advanced_oos_v2   sha dc7454d8  advanced_oos.pkl  oos_accuracy 0.565
            xgb_horizon5_v1   sha dc7454d8  advanced_oos.pkl  oos_accuracy 0.565
            xgb_horizon5_v3   sha dc7454d8  advanced_oos.pkl  oos_accuracy 0.5734   ← active

        Four names, one file, one digest — and two different out-of-sample
        accuracies. Identical bytes cannot have scored two different numbers on
        a held-out set, so at least one figure was measured against a model that
        is not this file and then attached to it. The one that disagrees is the
        version currently serving inference, and it is the number the dashboard
        prints as "ML MODEL ACCURACY 57.3%".

        Every per-entry check passes on this manifest: each digest matches its
        file, because it is the same file. Nothing in the system was positioned
        to notice, which is why this is reported rather than repaired — the
        correct accuracy is a measurement, not something a migration can infer.

        Returns a findings dict; ``ok`` is False when anything needs attention.
        """
        manifest = self._load()
        versions: dict[str, dict[str, Any]] = manifest.get("versions", {})

        by_digest: dict[str, list[str]] = {}
        missing: list[str] = []
        for name, entry in versions.items():
            digest = entry.get("sha256", "")
            if digest:
                by_digest.setdefault(digest, []).append(name)
            file_path = entry.get("file", "")
            if file_path and not self._resolve_artifact(entry).exists():
                missing.append(name)

        duplicates = {d: sorted(names) for d, names in by_digest.items() if len(names) > 1}

        conflicts: list[dict[str, Any]] = []
        for digest, names in duplicates.items():
            metrics: dict[str, set] = {}
            for field in ("oos_accuracy", "oos_sharpe", "train_rows"):
                values = {
                    round(float(versions[n][field]), 6)
                    for n in names
                    if versions[n].get(field) is not None and isinstance(versions[n][field], int | float)
                }
                if len(values) > 1:
                    metrics[field] = values
            if metrics:
                conflicts.append(
                    {
                        "sha256": digest,
                        "versions": names,
                        "file": versions[names[0]].get("file", ""),
                        "conflicting": {k: sorted(v) for k, v in metrics.items()},
                        "active_among_them": manifest.get("active_version") in names,
                    }
                )

        stale = self._entries_disagreeing_with_their_artifact(versions)

        authority_error = None
        if manifest.get("authoritative_version"):
            try:
                self.authoritative_entry()
            except (RuntimeError, OSError) as exc:
                authority_error = str(exc)

        return {
            "ok": not conflicts and not missing and not stale and authority_error is None,
            "total_versions": len(versions),
            "active_version": manifest.get("active_version"),
            "authoritative_version": manifest.get("authoritative_version"),
            "authoritative_error": authority_error,
            "duplicate_artifacts": duplicates,
            "metric_conflicts": conflicts,
            "missing_artifacts": missing,
            "stale_metrics": stale,
        }

    def _entries_disagreeing_with_their_artifact(self, versions: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """Entries whose recorded metrics contradict the artifact's own metadata.

        The trainer writes ``<stem>_meta.json`` beside the ``.pkl`` in the same
        run that produces it, so that file is the measurement and a registry
        entry is a copy of it. When a model is retrained **in place** — the same
        filename overwritten — every older entry still points at that path while
        describing the model that used to be there.

        That is what happened here. ``advanced_oos_meta.json`` records
        ``oos_accuracy 0.5734``, trained 2026-06-26, horizon 5. Three registry
        entries over that same file still claim 0.565, from before the retrain.
        Only ``xgb_horizon5_v3`` carries the artifact's real figure, which is why
        it was the odd one out in the conflict above — it is the only entry that
        was updated.

        Reported, not corrected: rewriting the stale entries to 0.5734 would
        assert that they describe the current model, and they do not. They
        describe a model that no longer exists on disk. Deleting them or
        re-registering is an operator decision.
        """
        findings: list[dict[str, Any]] = []
        for name, entry in versions.items():
            artifact = self._resolve_artifact(entry)
            if not entry.get("file") or not artifact.name or not artifact.exists():
                continue
            sidecar = artifact.with_name(f"{artifact.stem}_meta.json")
            if not sidecar.exists():
                continue
            try:
                meta = json.loads(sidecar.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            measured = meta.get("oos_accuracy")
            recorded = entry.get("oos_accuracy")
            if measured is None or recorded is None:
                continue
            try:
                if abs(float(measured) - float(recorded)) > 1e-6:
                    findings.append(
                        {
                            "version": name,
                            "file": str(artifact),
                            "recorded_oos_accuracy": float(recorded),
                            "artifact_oos_accuracy": float(measured),
                            "artifact_trained_at": meta.get("trained_at"),
                            "sidecar": str(sidecar),
                        }
                    )
            except (TypeError, ValueError):
                continue
        return findings

    # ── Queries ───────────────────────────────────────────────────────────────

    def active_version(self) -> dict[str, Any] | None:
        """Return the serving version only when its state is explicitly active.

        ``active_version`` is a serving pointer, not merely a name lookup. A
        quarantined, retired, or otherwise non-active entry must never be
        returned as eligible inference evidence, even if stale registry data
        still names it in the pointer.

        `None` here is a fact about the model, not a fault in this method: no
        version currently passes the promotion gate, so nothing is active. Read
        `serving_state()` for the whole answer — which pointer was refused, why,
        and what paper inference is using instead. The refusal is logged once per
        pointer per process: it was logged on every call, and a consumer that
        asks twice per request turned one true statement into log noise.
        """
        manifest = self._load()
        name = manifest.get("active_version")
        if not name:
            return None
        entry = manifest["versions"].get(name)
        if not entry or not is_active_state(entry.get("state")):
            state = entry.get("state") if entry else None
            if (name, state) not in _REFUSED_POINTERS_LOGGED:
                _REFUSED_POINTERS_LOGGED.add((name, state))
                logger.warning(
                    "ModelRegistry: no model is promoted — the serving pointer %r has state=%r. "
                    "serving_state() names the reason and any labelled paper substitute.",
                    name,
                    state,
                )
            return None
        return entry

    def serving_state(self) -> dict[str, Any]:
        """One honest answer to "what is serving inference, and why".

        Three facts that were previously scattered across a log line, a doc and
        a `None`: whether anything is promoted, which pointer was refused and in
        what state, and what — if anything — paper inference is allowed to use.
        The registry records the paper block explicitly (`serving.paper`) so the
        substitute is a decision someone wrote down rather than a fallback a
        loader invented.
        """
        manifest = self._load()
        pointer = manifest.get("active_version")
        entry = manifest["versions"].get(pointer) if pointer else None
        pointer_state = entry.get("state") if isinstance(entry, dict) else None
        promoted = bool(entry) and is_active_state(pointer_state)
        served = manifest.get("serving") if isinstance(manifest.get("serving"), dict) else {}
        paper = served.get("paper") if isinstance(served.get("paper"), dict) else None  # type: ignore[union-attr]
        paper_entry = manifest["versions"].get(paper.get("version")) if paper and paper.get("version") else None
        if promoted:
            reason = f"'{pointer}' is active and serving."
        elif served.get("reason"):  # type: ignore[union-attr]
            reason = str(served["reason"])  # type: ignore[index]
        elif pointer and entry:
            reason = f"the serving pointer '{pointer}' has state '{pointer_state}', so it is not served as active"
        elif pointer:
            reason = f"the serving pointer '{pointer}' names no version in this registry"
        else:
            reason = "the registry names no serving pointer"
        return {
            "promoted": pointer if promoted else None,
            "pointer": pointer,
            "pointer_state": pointer_state,
            "reason": reason,
            "assessed_at": served.get("assessed_at"),  # type: ignore[union-attr]
            "paper": (
                {
                    "version": paper.get("version"),
                    "present": paper_entry is not None,
                    "label": paper.get("label", ""),
                    "caveat": paper.get("caveat", ""),
                    "modes": list(paper.get("modes") or []),
                }
                if paper
                else None
            ),
        }

    def paper_serving(self, *, mode: str | None = None) -> dict[str, Any] | None:
        """The labelled model paper inference may use when nothing is promoted.

        Returns `None` — never a substitute nobody recorded — when the registry
        names no paper block, when the platform is not in a mode the block
        permits, or when the pointer resolves to a missing entry. The entry comes
        back with the block's `caveat` attached, so a caller cannot use it
        without having the reason in hand.

        The gate is the *trading mode* (`modes: ["paper"]`), not `APP_ENV`. A
        paper deployment usually runs with APP_ENV=production and PAPER_TRADING=true;
        keying on APP_ENV would let a quarantined model size live risk in exactly
        the configuration it must never reach.
        """
        state = self.serving_state()
        if state.get("promoted"):
            return None
        paper = state.get("paper")
        if not paper or not paper.get("version") or not paper.get("present"):
            return None
        allowed = paper.get("modes") or ["paper"]
        where = (mode if mode is not None else serving_mode()).strip().lower()
        if allowed and where not in {str(e).strip().lower() for e in allowed}:
            return None
        entry = self.get_version(str(paper["version"]))
        if not entry:
            return None
        return {
            "version": paper["version"],
            "entry": entry,
            "label": paper.get("label", ""),
            "caveat": paper.get("caveat", ""),
            "environment": where,
        }

    def paper_serving_path(self, *, mode: str | None = None) -> Path | None:
        """The resolved artifact for the labelled paper model, or None."""
        paper = self.paper_serving(mode=mode)
        if not paper:
            return None
        return self._resolve_artifact(paper["entry"])

    def active_path(self) -> Path | None:
        """Return the resolved active artifact path, independent of process cwd."""
        entry = self.active_version()
        if not entry:
            return None
        return self._resolve_artifact(entry)

    def entry_for_model(self, model: str) -> dict[str, Any] | None:
        """Return the registry entry behind tracker name *model*, or None.

        Tracker names are not registry versions. The drift detector tracks
        ``xgb_horizon5_v3``, ``USD_JPY_xgb``, ``lstm_signal`` and so on, while
        ``registry.json`` keys entries by version name and maps symbols through
        ``active_models``. Binding a reference to an artifact needs the ENTRY —
        its ``file``, ``sha256`` and ``feature_count`` — so this resolves the
        three shapes a tracker name can take:

        1. an exact version name (``xgb_horizon5_v3``);
        2. the active entry for a declared symbol (``USD_JPY_xgb`` -> USD_JPY);
        3. the bare active entry when the name matches its artifact stem.

        Returning None is a real answer: it means the model is not registered,
        and a caller binding a reference to it must then decline rather than
        assume an identity.
        """
        manifest = self._load()
        versions = manifest.get("versions")
        if not isinstance(versions, dict):
            return None

        name = str(model or "").strip()
        if not name:
            return None
        if name in versions:
            return versions[name]

        # `USD_JPY_xgb` -> symbol `USD_JPY`. Split on the last separator only, so
        # a symbol that itself contains an underscore survives.
        symbol_key, _, _model_type = name.rpartition("_")
        if symbol_key:
            by_symbol = self.active_version_for_symbol(symbol_key)
            if by_symbol is not None:
                return by_symbol

        # Fall back to the ACTIVE entry that names this model's artifact stem.
        # Only the active entry: a staging candidate stored as
        # `candidates/<run>/advanced_oos.pkl` shares the served model's stem, and
        # binding the `advanced_oos` tracker to it measured drift against a model
        # that serves nothing (and refused the served model's own reference).
        for entry in versions.values():
            if not isinstance(entry, dict) or not is_active_state(entry.get("state")):
                continue
            declared = str(entry.get("file") or "")
            if declared and Path(declared).stem == name:
                return entry
        return None

    def active_version_for_symbol(self, symbol: str) -> dict[str, Any] | None:
        """Return the active model explicitly mapped to *symbol*, or refuse.

        New manifests use ``active_models`` with canonical symbol keys. Legacy
        manifests remain readable, but their single active entry is eligible
        only for symbols that entry explicitly declares.
        """
        requested = _canonical_symbol(symbol)
        if not requested:
            return None

        manifest = self._load()
        versions = manifest.get("versions")
        if not isinstance(versions, dict):
            return None

        active_models = manifest.get("active_models")
        if active_models is None:
            name = manifest.get("active_version")
            entry = versions.get(name) if isinstance(name, str) else None
            if not isinstance(entry, dict) or not is_active_state(entry.get("state")):
                return None
            return entry if requested in _entry_symbols(entry) else None

        if not isinstance(active_models, dict):
            return None
        matches = [
            name for key, name in active_models.items() if isinstance(key, str) and _canonical_symbol(key) == requested
        ]
        if len(matches) != 1 or not isinstance(matches[0], str):
            return None

        entry = versions.get(matches[0])
        if not isinstance(entry, dict) or not is_active_state(entry.get("state")):
            return None
        if requested not in _entry_symbols(entry):
            return None
        return entry

    def active_path_for_symbol(self, symbol: str) -> Path | None:
        """Return the artifact path mapped to *symbol* without cross-symbol fallback."""
        entry = self.active_version_for_symbol(symbol)
        if not entry:
            return None
        return self._resolve_artifact(entry)

    def declared_identity(self) -> tuple[str, Path, dict[str, Any]] | None:
        """The manifest's declared record: its name, artifact path and entry, *whatever state is in*.

        ``active_version()`` answers the serving question, and refuses a
        quarantined, retired or otherwise non-active pointer on purpose — bytes
        in that state must not serve. That is not the same question as "which
        record does this manifest claim, and where are its bytes?", which three
        callers have to answer:

        * ``api/superadmin/ml_ai.py`` quotes the incumbent's OOS accuracy and
          must quote the same record's baseline beside it;
        * ``ml/component_skill.py`` names the evidence a model lacks rather
          than reporting "no registered model" for a record that exists;
        * ``ml/live_inference.py`` refuses bytes that do not match the digest
          recorded for them, which does not depend on whether they may serve.

        Returning the entry here never implies it may serve: the state travels
        with it, and ``active_version()`` remains the only serving pointer.
        ``None`` when the manifest names nothing, or names a version it does not
        describe.
        """
        manifest = self._load()
        name = manifest.get("authoritative_version") or manifest.get("active_version")
        if not isinstance(name, str) or not name.strip():
            return None
        entry = manifest.get("versions", {}).get(name)
        if not isinstance(entry, dict):
            return None
        return name, self._resolve_artifact(entry), dict(entry)

    def list_versions(self) -> dict[str, dict[str, Any]]:
        """Return all registered versions keyed by name."""
        return dict(self._load()["versions"])

    def get_version(self, name: str) -> dict[str, Any] | None:
        """Return a single version entry by name, or None."""
        return self._load()["versions"].get(name)

    def refresh_digest(self, name: str) -> str:
        """Recompute the SHA-256 digest for *name* without normalising changed bytes.

        This compatibility method is intentionally fail-closed. A changed model
        artifact is a new candidate and must be registered under a new version,
        evaluated, and promoted through the normal gates. Updating the digest of
        an existing entry after retraining would bind old OOS/P&L/trade evidence
        to different bytes and silently bypass the promotion boundary.

        Parameters
        ----------
        name : Version name whose artifact has been updated.

        Returns
        -------
        The new hex digest string.

        Raises
        ------
        KeyError          : If *name* is not in the registry.
        FileNotFoundError : If the artifact file no longer exists.
        """
        manifest = self._load()
        if name not in manifest["versions"]:
            raise KeyError(f"Version '{name}' not found in registry")

        entry = manifest["versions"][name]
        artifact = self._require_artifact(name, entry)
        old_digest = str(entry.get("sha256") or "")
        if not old_digest:
            raise RuntimeError(f"Version '{name}' has no registered SHA-256; re-register the artifact")

        new_digest = sha256_file(artifact)
        if new_digest != old_digest:
            raise RuntimeError(
                f"Refusing to refresh digest for '{name}': registered artifact bytes changed. "
                "Register the retrained artifact as a new version and pass ModelRegistry.promote() gates."
            )

        logger.debug("ModelRegistry: digest unchanged for '%s' (%s…)", name, new_digest[:12])
        return new_digest

    def record_verified_trade_evidence(
        self,
        name: str,
        evidence_path: Path,
        *,
        superseded_by: str,
        reason: str,
    ) -> dict[str, Any]:
        """Replace an entry's Sharpe claim with the figure a verified ledger supports.

        Why this method exists
        ----------------------
        `xgb_horizon5_v3` advertised ``sharpe: 1.52`` with
        ``sharpe_gate_passed: true``, both computed on a window its own
        ``metrics_caveat`` calls "base rate plus leakage, not skill". The clean
        figure is 0.684. There was no way to say so: `register` refuses an
        existing name, `refresh_digest` correctly refuses changed bytes, and
        `promote` puts a model forward. So the false claim could only be
        corrected by hand-editing JSON, which is exactly what a registry exists
        to prevent — and the claim survived several passes because there was no
        safe way to touch it.

        What it will and will not do
        ----------------------------
        It changes the Sharpe fields ONLY, and only when a caller supplies a
        ledger that `ml.verify_model.validate_trade_evidence` accepts as binding
        this entry's artifact. Everything that describes what the model IS —
        ``sha256``, ``file``, ``state``, ``oos_accuracy`` and its caveat — is left
        alone. A correction is not a promotion: the state does not move, no
        symlink moves, and nothing becomes eligible for live trading.

        Refusals, all deliberate:

        * the ledger must bind this entry's digest;
        * the ledger must reconcile row by row (`validate_trade_evidence` does it);
        * the previous figures are kept under ``superseded_metrics`` rather than
          deleted, because "it used to say 1.52" is the audit trail;
        * ``reason`` is required and non-empty — a correction without a stated
          cause is indistinguishable from a tidy-up.
        """
        manifest = self._load()
        if name not in manifest["versions"]:
            raise KeyError(f"Version '{name}' not found in registry")
        entry = manifest["versions"][name]

        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("a correction needs a stated reason; 'tidy-up' is not one")
        if not isinstance(superseded_by, str) or not superseded_by.strip():
            raise ValueError("a correction needs the path of the evidence that supersedes it")

        # Local import: ml.verify_model imports this module.
        from ml.verify_model import validate_trade_evidence

        digest = str(entry.get("sha256") or "")
        if not digest:
            raise RuntimeError(f"Version '{name}' has no registered SHA-256; nothing to bind a ledger to")

        # The CONTRADICTION has not verified. That distinction is the whole point:
        # a ledger that fails the gate is precisely what makes a "gate passed"
        # claim false, so requiring it to pass would refuse every legitimate
        # correction and leave only the option of deleting the entry or editing
        # JSON by hand. `validate_trade_evidence` does the row-by-row
        # reconciliation and binding; `passed` additionally asks whether the
        # resulting Sharpe clears the gate, and here it must NOT.
        # Integrity-only: a correction may be justified by a derived ledger (the
        # clean-OOS reconstruction is exactly that), but it can never PROMOTE on
        # one. `require_realized=False` here, and `sharpe_gate_passed` below is
        # still whatever the numbers say — a derivation can lower a claim, which
        # is all this method is for.
        verified, detail, metrics = validate_trade_evidence(Path(evidence_path), digest, require_realized=False)
        if not metrics:
            raise RuntimeError(
                f"Refusing to correct '{name}': the supplied ledger does not bind this "
                f"artifact or does not reconcile — {detail}"
            )

        previous = {
            "sharpe": entry.get("sharpe"),
            "sharpe_se": entry.get("sharpe_se"),
            "sharpe_gate_passed": entry.get("sharpe_gate_passed"),
            "n_trades": entry.get("n_trades"),
        }
        entry["sharpe"] = round(float(metrics["sharpe"]), 4)
        entry["sharpe_se"] = round(float(metrics["sharpe_se"]), 4)
        entry["sharpe_gate_passed"] = bool(
            metrics["sharpe"] >= _SHARPE_GATE_MIN and metrics["sharpe_se"] <= _SHARPE_GATE_MAX_SE
        )
        entry["n_trades"] = int(metrics["n_trades"])
        entry["metrics_corrected_at"] = datetime.now(UTC).isoformat()
        entry["metrics_correction_reason"] = reason.strip()
        entry["superseded_metrics"] = {
            **previous,
            "superseded_by": superseded_by.strip(),
            "note": (
                "These figures came from the evaluation this correction supersedes and "
                "must not be quoted as current. Kept rather than deleted so the change "
                "is auditable."
            ),
        }
        # A corrected claim that still fails its own gate must not read as passed
        # upward anywhere: the caveat is extended, not replaced.
        if not entry["sharpe_gate_passed"]:
            now_iso = now[:10] if isinstance(now := datetime.now(UTC).isoformat(), str) else "unknown"
            # REPLACE the correction paragraph, do not append to it. The first
            # implementation appended, so a second correction produced two
            # "Sharpe corrected" paragraphs — the older one naming a figure that
            # was no longer current, and the newer one describing a different
            # supersession. A caveat that accumulates stale claims is worse than
            # no caveat, because it reads as diligence.
            #
            # The superseding reason is the caller's, not a constant: it was
            # hardcoded to "the recorded 1.52 came from the leakage-contaminated
            # window", which was true of the first correction and false of the
            # second (a horizon repair), so the text asserted a cause that had
            # not happened.
            marker = "\n---\nSharpe correction:"
            caveat = str(entry.get("metrics_caveat") or "")
            if marker in caveat:
                caveat = caveat.split(marker)[0]
            entry["metrics_caveat"] = (
                f"{caveat.rstrip()}\n"
                f"{marker}\n"
                f"Corrected {now_iso}: the verified clean-OOS figure is "
                f"{entry['sharpe']:.4f} (SE {entry['sharpe_se']:.4f}, n={entry['n_trades']}), "
                f"which does NOT meet the {_SHARPE_GATE_MIN} gate. Reason: "
                f"{superseded_by.strip()}. Superseded figures are preserved under "
                "`superseded_metrics` and must not be quoted as current."
            )

        self._save(manifest)
        logger.info(
            "ModelRegistry: corrected Sharpe for '%s' from %s to %.4f (gate %s)",
            name,
            previous.get("sharpe"),
            entry["sharpe"],
            "pass" if entry["sharpe_gate_passed"] else "FAIL",
        )
        return entry

    def retire(self, name: str) -> None:
        """Mark *name* as retired without changing the active version."""
        manifest = self._load()
        if name not in manifest["versions"]:
            raise KeyError(f"Version '{name}' not found in registry")
        manifest["versions"][name]["state"] = STATE_RETIRED
        self._save(manifest)
        logger.info("ModelRegistry: retired '%s'", name)

    def rollback(self, name: str) -> dict[str, Any]:
        """
        Restore an unchanged, previously promoted model in an emergency.

        Used exclusively for emergency rollbacks where a previously-validated
        model must be restored immediately without re-running the Sharpe/PnL
        gates. The registry itself requires a prior promotion and refuses staging
        candidates or changed artifact bytes; rollback cannot replace promotion.

        Parameters
        ----------
        name : Version name to roll back to.

        Returns
        -------
        The updated version entry.

        Raises
        ------
        KeyError          : If *name* is not in the registry.
        FileNotFoundError : If the artifact *name* records does not exist. The
                            manifest is left untouched: a rollback that cannot
                            repoint ``current.pkl`` must not report itself done.
        RuntimeError      : If ``current.pkl`` does not resolve to the restored
                            artifact afterwards.

        The pointer is repointed from ``file``, the field :meth:`register`
        writes. This used to read ``artifact_path``, which nothing has ever
        written, so ``current.pkl`` kept serving the model being rolled back
        FROM while the manifest named the one rolled back TO (A0 dry run).
        """
        manifest = self._load()
        if manifest.get("active_models"):
            raise RuntimeError(
                "single-model rollback is disabled for bundle registries; a complete validated bundle rollback is required"
            )
        if name not in manifest["versions"]:
            raise KeyError(f"Version '{name}' not found in registry")

        entry = manifest["versions"][name]
        artifact = self._require_artifact(name, entry)
        if (
            not isinstance(entry.get("promoted_at"), str)
            or not entry["promoted_at"].strip()
            or not (entry.get("state") == STATE_RETIRED or is_active_state(entry.get("state")))
        ):
            raise RuntimeError(f"Rollback refused for '{name}': version was not previously promoted")
        if entry.get("oos_leakage_contaminated") is True:
            # An emergency restore is for a model that was qualified and has since
            # misbehaved. A model whose evaluation is recorded as contaminated was
            # never qualified, and rolling back to it would undo the quarantine at
            # 3am without re-qualifying a single byte — the exact bypass the
            # promotion gate exists to close.
            raise RuntimeError(
                f"Rollback refused for '{name}': its evaluation is recorded as leakage-contaminated, "
                "so it was never a qualified model to restore"
            )
        if str(entry.get("evidence") or "").strip().lower() == "none":
            raise RuntimeError(f"Rollback refused for '{name}': no evaluation evidence exists for these bytes")
        if sha256_file(artifact) != entry.get("sha256"):
            raise RuntimeError(f"Rollback refused for '{name}': model artifact checksum has changed")

        old_manifest = json.loads(json.dumps(manifest))

        # Retire the current active version
        prev_active = manifest.get("active_version")
        if prev_active and prev_active != name:
            prev = manifest["versions"].get(prev_active)
            if prev:
                prev["state"] = STATE_RETIRED
                logger.info("ModelRegistry.rollback: retired previous active '%s'", prev_active)

        # Promote the target version without gate checks
        entry["state"] = STATE_ACTIVE
        entry["promoted_at"] = datetime.now(UTC).isoformat()
        manifest["active_version"] = name
        self._save_with_pointer(old_manifest, manifest, artifact)
        symlink = self._path.parent / _SYMLINK_NAME
        if symlink.resolve() != artifact.resolve():
            logger.error(
                "ModelRegistry.rollback: manifest names '%s' active but current.pkl resolves to %s, not %s",
                name,
                symlink.resolve(),
                artifact.resolve(),
            )
            raise RuntimeError(
                f"rollback to '{name}' is recorded in the manifest but current.pkl was not repointed at {artifact}"
            )

        logger.info("ModelRegistry.rollback: rolled back to '%s' (gates bypassed)", name)
        return entry

    # ── Bootstrap from existing meta ──────────────────────────────────────────

    def bootstrap_from_meta(
        self,
        meta_path: Path | None = None,
        model_path: Path | None = None,
        name: str = "advanced_oos_v1",
        promote: bool = False,
    ) -> dict[str, Any] | None:
        """
        Seed the registry from an existing ``advanced_oos_meta.json``.

        Useful on first deploy when the registry.json does not yet exist.
        If *name* is already registered, this is a no-op.

        Parameters
        ----------
        meta_path  : Path to advanced_oos_meta.json (default: saved_models/).
        model_path : Path to the .pkl artifact (default: saved_models/advanced_oos.pkl).
        name       : Version name to register under.
        promote    : If True, attempt to promote after registration.

        Returns
        -------
        The version entry dict, or None if the artifact is missing.
        """
        meta_path = meta_path or (_SAVED / "advanced_oos_meta.json")
        model_path = model_path or (_SAVED / "advanced_oos.pkl")

        # Already registered — skip
        manifest = self._load()
        if name in manifest["versions"]:
            logger.debug("ModelRegistry.bootstrap_from_meta: '%s' already registered", name)
            return manifest["versions"][name]

        if not model_path.exists():
            logger.warning("ModelRegistry.bootstrap_from_meta: artifact not found: %s", model_path)
            return None

        # Parse meta
        meta: dict[str, Any] = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
            except Exception as exc:
                logger.warning("bootstrap_from_meta: meta parse error: %s", exc)

        sg = meta.get("sharpe_gate", {})
        entry = self.register(
            name=name,
            file_path=model_path,
            oos_accuracy=float(meta.get("oos_accuracy", 0.0)),
            oos_auc=float(meta.get("oos_auc", 0.0)),
            oos_p_value=float(meta.get("oos_p_value", 1.0)),
            sharpe_gate_passed=sg.get("gate_passed", False),
            n_trades=int(sg["n_trades"]) if sg.get("n_trades") is not None else None,
            sharpe=float(sg["sharpe"]) if sg.get("sharpe") is not None else None,
            feature_count=int(meta.get("feature_count", 0)),
            notes="Bootstrapped from advanced_oos_meta.json",
            data_end=meta.get("data_end"),
            oos_majority_baseline_accuracy=meta.get("oos_majority_baseline_accuracy"),
            oos_auc_ci_low=meta.get("oos_auc_ci_low"),
            oos_balanced_accuracy=meta.get("oos_balanced_accuracy"),
            oos_base_rate=meta.get("oos_base_rate"),
            symbol=meta.get("symbol") or meta.get("instrument"),
            symbols=meta.get("symbols"),
            timeframe_s=meta.get("timeframe_s"),
            target_horizon_bars=(
                meta.get("target_horizon_bars") if meta.get("target_horizon_bars") is not None else meta.get("horizon")
            ),
        )

        if promote:
            try:
                entry = self.promote(name)
            except RuntimeError as exc:
                logger.warning("ModelRegistry.bootstrap_from_meta: promotion blocked: %s", exc)

        return entry


# ── Module-level singleton ────────────────────────────────────────────────────

_registry: ModelRegistry | None = None


def get_registry() -> ModelRegistry:
    """Return the module-level ModelRegistry singleton."""
    global _registry
    if _registry is None:
        _registry = ModelRegistry()
    return _registry
