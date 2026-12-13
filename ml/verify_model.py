# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
ml/verify_model.py
==================
Model integrity verifier — run in CI and before deployment.

Callers: `scripts/ci/gate_d_model_accuracy.py` (CI Gate D), `ci.yml`,
`retrain.yml`, `quarterly_retrain.yml`, and `scripts/retrain.sh`, which refuses
to deploy when this exits non-zero.

NOT run at process startup, which this line used to claim. `core/main_loop.py`
calls `_verify_model_registry()`, a narrower check that verifies the active
model's SHA-256 via ModelRegistry and nothing else — so the Sharpe floor, the
trade-count credibility floor, the state check and the meta reconciliation
below are enforced before deployment only. A model promoted out of band would
serve without meeting them.

Checks:
  1. current.pkl symlink exists and resolves to a real file
  2. Symlink target matches the registry active_version file
  3. SHA-256 of the pkl matches the registry entry
  4. Active model has sharpe_gate_passed=True
  5. Active model state == "active"
  6. Meta file is consistent with registry (horizon, sharpe, sha256)

Exit codes:
  0 — all checks passed
  1 — one or more checks failed (details printed to stderr)

Usage:
  python -m ml.verify_model
  python ml/verify_model.py
"""

from __future__ import annotations

import hashlib
import json
import math

from ml.sharpe_uncertainty import sharpe_standard_error
import os
import sys
from pathlib import Path
from statistics import mean, stdev

from ml.artifact_provenance import SIDECAR_DIGEST_FIELDS, digest_matches, sidecar_digest

_SAVED = Path(__file__).parent / "saved_models"
_REGISTRY = _SAVED / "registry.json"
_SYMLINK = _SAVED / "current.pkl"
#: Fallback sidecar, used only when the active artifact cannot be resolved.
#: The real sidecar is derived from whichever artifact the registry serves —
#: see ``_sidecar_for``. This constant used to be the only source of truth,
#: which assumed the active artifact was always `advanced_oos.pkl`. When the
#: registry's active_version moved to a digest-suffixed file, verify_model kept
#: reading the OTHER model's sidecar and reported a digest mismatch against
#: itself: it compared artfact dc7454d8 to sidecar 900b33a9 and blamed the
#: sidecar, when the two simply described different models.
_META = _SAVED / "advanced_oos_meta.json"
_TRADE_EVIDENCE = _SAVED / "trade_evidence.json"

_REQUIRED_SHARPE = 1.0  # minimum credible Sharpe for production
_REQUIRED_N = 600  # minimum OOS trades for credible Sharpe


def _sidecar_for(artifact: Path | None) -> Path:
    """Return the sidecar written beside *artifact*, or the legacy fallback.

    The trainer writes ``<stem>_meta.json`` next to ``<stem>.pkl`` in the same
    run, so the sidecar is the measurement of THOSE bytes. Deriving it from the
    resolved artifact keeps verify_model honest when the serving pointer moves:
    previously it read a fixed filename, so a registry whose active artifact had
    a different stem was checked against another model's measurements.
    """
    if artifact is None:
        return _META
    candidate = artifact.with_name(f"{artifact.stem}_meta.json")
    if candidate.exists():
        return candidate
    # No sidecar beside the artifact. Prefer the configured path when it exists,
    # because that is where a legacy tree or a test fixture puts it — and a
    # genuinely wrong sidecar is still caught: every caller compares the
    # sidecar's recorded digest against the active artifact's, so falling back
    # cannot silently pass another model's measurements off as this one's.
    if _META.exists():
        return _META
    return candidate


#: What a ledger's `evidence_kind` must say for it to be a record of REALISED
#: trades. Anything else is a derivation from the model's own evaluation.
#:
#: This exists because nothing checked it. A ledger reconstructed from the served
#: model's out-of-sample probabilities — no order ever placed — altered only by
#: adding 0.0005 to every return, verified at Sharpe 1.046 and PASSED this gate.
#: Reconciliation checks that the arithmetic is self-consistent, which a
#: derivation is; the multiplication and shifting that fabricates a passing
#: Sharpe preserves self-consistency perfectly. So the gate could be satisfied by
#: evidence that proves nothing about execution, which is the one thing it is for.
REALIZED_EVIDENCE_KINDS = frozenset({"realized_trades", "realized_paper_trades"})

#: Which plane produced a ledger's fills. `paper_broker` fills are the platform's
#: own simulated broker; `venue_practice` fills came from a real venue's practice
#: account. Both are realised paper evidence, and they are NOT the same strength.
EVIDENCE_PLANES = frozenset({"paper_broker", "venue_practice"})

#: A ledger claiming venue fills must carry this proof. Enforced HERE, at the gate,
#: and not only in the exporter that writes the label.
VENUE_PROOF_ACCOUNT_TYPE = "practice"


def validate_trade_evidence(
    path: Path,
    model_sha256: str,
    *,
    expected_symbol: str | None = None,
    require_realized: bool = True,
    expected_horizon: int | None = None,
) -> tuple[bool, str, dict]:
    """Recompute the trade gate from an artifact-bound, cost-adjusted ledger.

    A summary, a classification bar count, or a claimed Sharpe never counts as
    evidence. Each trade carries its gross and cost fractions so the net P&L
    can be reconciled independently. The schema is intentionally small enough
    to inspect and archive alongside each promoted model.

    ``require_realized`` (default True) additionally demands that the ledger
    declares itself a record of executed trades. Pass False only to check the
    INTEGRITY of a derived ledger — a reconstruction for drift measurement or an
    audit — never to qualify a model. See ``REALIZED_EVIDENCE_KINDS``.
    """
    empty: dict = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return (
            False,
            f"trade evidence unavailable or invalid at {path}: {exc}. The file must be a JSON object "
            "whose model_sha256 equals the active artifact's sha256",
            empty,
        )
    recorded_digest, bind_why = sidecar_digest(data)
    if recorded_digest is None or recorded_digest != model_sha256:
        # Read through the shared declaration (both known names; disagreeing
        # names record no digest), so a ledger written under either field
        # binds — and an unknown or self-contradicting one is refused.
        detail = f" ({bind_why})" if bind_why else ""
        return False, f"trade evidence does not bind the active artifact{detail}", empty

    if require_realized:
        kind = data.get("evidence_kind")
        if kind is None:
            # Absence is not permission. An unlabelled ledger is exactly the
            # shape a hand-written one takes, and the default must not be the
            # permissive one.
            return (
                False,
                "trade evidence declares no evidence_kind, so it cannot be shown to "
                f"record realised fills (expected one of {sorted(REALIZED_EVIDENCE_KINDS)})",
                empty,
            )
        if str(kind) not in REALIZED_EVIDENCE_KINDS:
            return (
                False,
                f"trade evidence is a {kind!r}, not a record of realised trades. A "
                "derivation from the model's own evaluation cannot qualify it for "
                "live trading, however well its arithmetic reconciles — "
                "reconciliation proves the ledger is self-consistent, not that "
                "anything was executed.",
                empty,
            )

    # EVIDENCE-PLANE VALIDATION AT THE GATE BOUNDARY.
    #
    # The campaign validates its own plane before exporting, which stops the
    # campaign from lying. It stops nobody else. `trade_evidence.json` is a file on
    # disk that a human can edit, and a ledger whose rows were produced by the
    # internal paper broker could have its label changed to `venue_practice` — an
    # upgrade from "our simulator says so" to "a venue confirmed it" — and the gate
    # would have accepted it, because it did not know the field existed.
    #
    # Validation that only runs in the producer is not validation of the artifact.
    #
    # This lives INSIDE the `require_realized` branch on purpose. The plane answers
    # "whose fills were these?", which is only a question worth asking when the
    # answer is being used to qualify a model. An audit (`require_realized=False`)
    # explicitly claims nothing about provenance — it asks whether the arithmetic
    # reconciles — and demanding a plane there would refuse to audit a
    # reconstruction for not being something it never said it was. A test caught
    # this: `test_but_its_integrity_can_still_be_checked` is the only way to correct
    # a registry number honestly, and the plane check had closed it.
    if require_realized:
        # EVIDENCE-PLANE VALIDATION AT THE GATE BOUNDARY.
        #
        # The campaign validates its own plane before exporting, which stops the
        # campaign from lying. It stops nobody else. `trade_evidence.json` is a file on
        # disk that a human can edit, and a ledger whose rows were produced by the
        # internal paper broker could have its label changed to `venue_practice` — an
        # upgrade from "our simulator says so" to "a venue confirmed it" — and the gate
        # would have accepted it, because it did not know the field existed.
        #
        # Validation that only runs in the producer is not validation of the artifact.
        plane = data.get("evidence_plane")
        if plane is None:
            return (
                False,
                "trade evidence declares no evidence_plane, so it cannot be shown to record "
                f"fills from a known source (expected one of {sorted(EVIDENCE_PLANES)})",
                empty,
            )
        if str(plane) not in EVIDENCE_PLANES:
            return (
                False,
                f"trade evidence declares evidence_plane {plane!r}, which is not one of {sorted(EVIDENCE_PLANES)}",
                empty,
            )
        if str(plane) == "venue_practice":
            proof = data.get("venue_evidence")
            if not isinstance(proof, dict):
                return (
                    False,
                    "trade evidence claims venue_practice fills but carries no venue_evidence "
                    "block. A plane label that can be set by editing the file is not evidence "
                    "of anything.",
                    empty,
                )
            if proof.get("account_type") != VENUE_PROOF_ACCOUNT_TYPE:
                return (
                    False,
                    "trade evidence claims venue_practice fills but its venue_evidence "
                    f"account_type is {proof.get('account_type')!r}, not "
                    f"{VENUE_PROOF_ACCOUNT_TYPE!r}. A live account's fills are not practice "
                    "evidence.",
                    empty,
                )
            order_ids = proof.get("order_ids")
            if not isinstance(order_ids, list) or not order_ids:
                return (
                    False,
                    "trade evidence claims venue_practice fills but venue_evidence carries no "
                    "order_ids, so no fill can be traced to a venue order",
                    empty,
                )

    symbols = data.get("symbols")
    if not isinstance(symbols, list) or not symbols:
        return False, "trade evidence has no symbols with realized trades", empty
    if expected_symbol is not None:
        canonical_expected = "".join(char for char in expected_symbol.upper() if char.isascii() and char.isalnum())
        canonical_observed = {
            "".join(char for char in str(group.get("symbol", "")).upper() if char.isascii() and char.isalnum())
            for group in symbols
            if isinstance(group, dict)
        }
        if not canonical_expected or canonical_observed != {canonical_expected}:
            return False, "trade evidence symbol set does not match the candidate instrument", empty
    returns: list[float] = []
    costs: list[float] = []
    seen: set[tuple[str, str]] = set()
    for group in symbols:
        if not isinstance(group, dict) or not isinstance(group.get("symbol"), str) or not group["symbol"]:
            return False, "trade evidence has an invalid symbol", empty
        trades = group.get("trades")
        if not isinstance(trades, list):
            return False, "trade evidence symbol has no trade rows", empty
        for row in trades:
            if not isinstance(row, dict) or not isinstance(row.get("id"), (str, int)):
                return False, "trade evidence row has no unique trade id", empty
            key = (group["symbol"], str(row["id"]))
            if key in seen:
                return False, "trade evidence contains a duplicate trade id", empty
            seen.add(key)
            try:
                raw, cost, net = (float(row[k]) for k in ("raw_return", "cost_return", "net_return"))
            except (KeyError, TypeError, ValueError):
                return False, "trade evidence row lacks numeric raw, cost, or net return", empty
            if not all(math.isfinite(x) for x in (raw, cost, net)) or cost < 0:
                return False, "trade evidence has non-finite returns or negative execution cost", empty
            if not math.isclose(raw - cost, net, rel_tol=1e-9, abs_tol=1e-10):
                return False, "trade evidence net return does not reconcile with raw return minus cost", empty
            returns.append(net)
            costs.append(cost)
    n = len(returns)
    # The ledger must measure the horizon the model predicts. Absent from the
    # file entirely until 2026-11-14, which is how a 1-bar ledger for a 5-bar
    # model went unnoticed: nothing recorded what the rows meant.
    #
    # Optional rather than required, because requiring it invalidates every
    # historical ledger and the Sharpe is measurably insensitive to the horizon
    # (0.6841 at 1 bar vs 0.6822 at 5). If present it must agree, and a
    # disagreement is a refusal — a label that can be wrong is worse than none.
    ledger_horizon = data.get("horizon")
    if ledger_horizon is not None:
        try:
            ledger_horizon_int = int(ledger_horizon)
        except (TypeError, ValueError):
            return (
                False,
                f"trade evidence declares a non-numeric horizon {ledger_horizon!r}",
                {"n_trades": n},
            )
        if expected_horizon is not None and ledger_horizon_int != int(expected_horizon):
            return (
                False,
                f"trade evidence measures a {ledger_horizon_int}-bar horizon but the "
                f"model predicts {int(expected_horizon)} bars; the ledger is not "
                "measuring what the model does",
                {"n_trades": n},
            )

    if n < _REQUIRED_N:
        return False, f"trade evidence n_trades={n} < required {_REQUIRED_N}", {"n_trades": n}
    volatility = stdev(returns)
    if volatility <= 0:
        return False, "trade evidence has zero trade-return dispersion", {"n_trades": n}
    # A caller-supplied multiplier could manufacture a high Sharpe from weak
    # returns. The current trade-gate convention is fixed at 100 periods/year
    # (factor 10), so a report cannot choose a larger factor to pass.
    #
    # OD-06 (owner decision, 2026-11-14): KEEP factor 10. Recorded here because
    # the factor decides the verdict and that must not be invisible:
    #
    #     the same ledger, mean/std = 0.0682
    #       factor 10          -> Sharpe 0.6822  -> FAILS the 1.0 gate
    #       factor sqrt(252)   -> Sharpe 1.0830  -> PASSES it
    #
    # The convention alone flips this model from unpromotable to promotable, so
    # any change to it is a change to what "passing" means — and would
    # retroactively alter every historical gate result at once. Factor 10 is
    # arbitrary in the sense that it is not derived from the data; it is not
    # arbitrary in that the 1.0 threshold was calibrated against it. Changing
    # one without the other is how a gate gets quietly loosened.
    factor = data.get("annualization_factor")
    if isinstance(factor, bool) or not isinstance(factor, (int, float)) or not math.isfinite(factor):
        return False, "trade evidence requires a finite annualization_factor", {"n_trades": n}
    if factor != 10:
        return False, "trade evidence annualization_factor must equal the gate's fixed factor 10", {"n_trades": n}
    # The gate charges at least the MEASURED cost (ADR 0076, accepted by 0077, owner
    # decision 2026-12-12). A ledger whose mean recorded cost is below the paper
    # broker's measured cost per trade is topped up by the difference on every
    # row, so the verdict is judged at the measured cost whatever cost the ledger
    # was built with. A realised ledger whose costs ARE the measurement is
    # unchanged. The ledger's own figure stays reported as
    # `sharpe_at_recorded_cost`, which is what the registry records.
    from ml.trade_costs import STRESS_COST_BPS, measured_cost_bps

    measured_bps = measured_cost_bps()
    if measured_bps is None:
        return (
            False,
            "no measured trade cost in ml/saved_models/paper_evidence.json — the gate cannot know what a "
            "trade costs, so it does not judge one (fail closed)",
            {"n_trades": n},
        )
    recorded_cost = mean(costs)

    def _sharpe_at(cost_fraction: float) -> tuple[float, float]:
        top_up = max(0.0, cost_fraction - recorded_cost)
        charged = [r - top_up for r in returns]
        return mean(charged) / volatility * factor, mean(charged)

    recorded_sharpe = mean(returns) / volatility * factor
    sharpe, charged_mean = _sharpe_at(measured_bps / 10_000.0)
    stress_sharpe, stress_mean = _sharpe_at(STRESS_COST_BPS / 10_000.0)
    # One definition of the Sharpe standard error, shared with the recorder that
    # writes the ledger. These disagreed by 4.41x on the same file (1.1043 vs
    # 0.2506) until they were unified — see ml/sharpe_uncertainty.py.
    se = sharpe_standard_error(sharpe, n)
    metrics = {
        "n_trades": n,
        "sharpe": sharpe,
        "sharpe_se": se,
        "sharpe_at_recorded_cost": recorded_sharpe,
        "recorded_cost_bps": recorded_cost * 10_000.0,
        "charged_cost_bps": max(measured_bps, recorded_cost * 10_000.0),
        "mean_net_return": charged_mean,
        # Reported beside the verdict, never part of it (see ml/trade_costs.py).
        "stress_cost_bps": STRESS_COST_BPS,
        "stress_sharpe": stress_sharpe,
        "stress_mean_net_return": stress_mean,
        "stress_profitable": stress_mean > 0.0,
    }
    if sharpe < _REQUIRED_SHARPE or se > 0.10:
        return (
            False,
            f"verified trade Sharpe={sharpe:.4f} at {metrics['charged_cost_bps']:.2f} bps, SE={se:.4f} "
            "does not meet gate",
            metrics,
        )
    return (
        True,
        f"verified {n} cost-adjusted trades (Sharpe={sharpe:.4f} at {metrics['charged_cost_bps']:.2f} bps, "
        f"SE={se:.4f})",
        metrics,
    )


def verify_live_evidence(model_path: Path, meta_path: Path, pointer_path: Path) -> tuple[bool, str]:
    """Validate the exact serving artifact and its independently recomputed ledger."""
    if not pointer_path.is_symlink() or not model_path.is_file() or pointer_path.resolve() != model_path.resolve():
        return False, "serving pointer does not resolve to the active model"
    digest = _sha256(model_path)
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"model metadata unavailable: {exc}"
    recorded, why = digest_matches(meta, digest)
    if not recorded:
        return False, f"advanced_oos_meta.json does not record an artifact-bound digest: {why}"
    passed, reason, _metrics = validate_trade_evidence(meta_path.parent / "trade_evidence.json", digest)
    return passed, reason


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(*, ci_quarantine: bool = False) -> list[str]:
    """Return refusals; CI quarantine validates identity for paper builds only."""
    failures: list[str] = []

    # ── Load registry ─────────────────────────────────────────────────────────
    if not _REGISTRY.exists():
        return [f"registry.json not found at {_REGISTRY}"]
    try:
        reg = json.loads(_REGISTRY.read_text())
    except json.JSONDecodeError as exc:
        return [f"registry.json is not valid JSON: {exc}"]

    active_key = reg.get("active_version")
    if not active_key:
        failures.append("registry.json missing 'active_version'")
        return failures

    versions = reg.get("versions", {})
    if active_key not in versions:
        failures.append(f"active_version '{active_key}' not found in registry versions")
        return failures

    entry = versions[active_key]

    # ── Check 1: symlink exists ───────────────────────────────────────────────
    if not _SYMLINK.exists():
        failures.append(f"current.pkl symlink missing at {_SYMLINK}")
    elif not _SYMLINK.is_symlink():
        failures.append(f"current.pkl is not a symlink — must be a symlink to {entry['file']}")
    else:
        # ── Check 2: symlink resolves to registry file ────────────────────────
        resolved = _SYMLINK.resolve()
        expected = (_SAVED.parent.parent / entry["file"]).resolve()
        # Also accept relative resolution from saved_models dir
        expected_rel = (_SAVED / Path(entry["file"]).name).resolve()
        if resolved not in (expected, expected_rel):
            link_target = os.readlink(_SYMLINK)
            failures.append(
                f"current.pkl → '{link_target}' resolves to {resolved}\n"
                f"  expected: {expected} (registry active_version={active_key})"
            )
        else:
            # ── Check 3: SHA-256 integrity ────────────────────────────────────
            actual_sha = _sha256(resolved)
            expected_sha = entry.get("sha256", "")
            if not expected_sha:
                failures.append(f"registry entry '{active_key}' has no sha256 — cannot verify integrity")
            elif actual_sha != expected_sha:
                failures.append(
                    f"SHA-256 mismatch for {resolved.name}:\n  actual:   {actual_sha}\n  registry: {expected_sha}"
                )

    # ── Check 4: Sharpe gate ──────────────────────────────────────────────────
    sharpe = entry.get("sharpe", 0.0)
    gate_passed = entry.get("sharpe_gate_passed", False)
    n_trades = entry.get("n_trades")

    # `--ci-quarantine` validates IDENTITY for paper builds and nothing else —
    # that is this function's own contract, stated in its first line. The Sharpe
    # checks below were nevertheless enforced in quarantine mode, which went
    # unnoticed while the shipped entry advertised sharpe=1.52 /
    # sharpe_gate_passed=true. Correcting that entry to its verified 0.6841
    # exposed it: paper CI would have started failing for a QUALITY reason while
    # claiming to be a quarantine, and the obvious "fix" would have been to stop
    # correcting the number.
    #
    # So the contract is now the behaviour: quarantine checks that the bytes are
    # the bytes the registry names, and says nothing about whether the model is
    # good enough to trade. The strict form — the real gate — still enforces both,
    # and a paper-quarantine pass is not evidence of quality. It is printed as
    # `PAPER QUARANTINE (no live evidence)` for exactly that reason.
    if not ci_quarantine:
        if not gate_passed:
            failures.append(
                f"active model '{active_key}' has sharpe_gate_passed=False (sharpe={sharpe}, n_trades={n_trades})"
            )
        if sharpe < _REQUIRED_SHARPE:
            failures.append(f"active model '{active_key}' Sharpe={sharpe} < required {_REQUIRED_SHARPE}")
        if not isinstance(n_trades, int) or isinstance(n_trades, bool) or n_trades < _REQUIRED_N:
            failures.append(
                f"active model '{active_key}' n_trades={n_trades} < required {_REQUIRED_N} (Sharpe not credible)"
            )

    # ── Check 5: state == "active" or explicitly quarantined ────────────────
    state = entry.get("state", "unknown")
    quarantined = state == "quarantined" and entry.get("oos_leakage_contaminated") is True
    if state != "active" and not quarantined:
        failures.append(f"active_version '{active_key}' has state='{state}', expected 'active'")

    # ── Check 6: meta consistency ─────────────────────────────────────────────
    # Follow the artifact the registry actually serves. Resolving this from the
    # symlink target rather than a fixed filename is what stops the check from
    # comparing one model's bytes to another model's measurements.
    served = None
    if _SYMLINK.is_symlink() and _SYMLINK.exists():
        served = _SYMLINK.resolve()
    # `_sidecar_for` returns the legacy `_META` whenever the artifact-stem
    # sidecar is absent, so a tree whose sidecar lives at a redirected path (as
    # the unit tests arrange) keeps working, and a tree that ships a sidecar
    # beside a digest-suffixed artifact is read correctly.
    meta_path = _sidecar_for(served) if served is not None else _META
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text())
        except json.JSONDecodeError as exc:
            failures.append(f"{meta_path.name} is not valid JSON: {exc}")
            meta = {}

        # horizon must match
        meta_horizon = meta.get("horizon")
        reg_horizon = entry.get("horizon")
        if meta_horizon is not None and reg_horizon is not None and meta_horizon != reg_horizon:
            failures.append(f"horizon mismatch: meta={meta_horizon}, registry={reg_horizon}")

        # sha256 in meta must match registry
        meta_sha = meta.get("sha256")
        reg_sha = entry.get("sha256")
        if meta_sha and reg_sha and meta_sha != reg_sha:
            failures.append(f"sha256 mismatch between meta ({meta_sha[:12]}…) and registry ({reg_sha[:12]}…)")

        # A training summary with a valid classification holdout is useful for
        # paper CI but cannot certify live trade outcomes. Legacy `sha256` is
        # not an artifact-bound trade receipt: require the explicit new field.
        sidecar_sha, sidecar_why = sidecar_digest(meta)
        sidecar_fields_present = any(field in meta for field in SIDECAR_DIGEST_FIELDS)
        if (not ci_quarantine or sidecar_fields_present) and sidecar_sha != reg_sha:
            detail = sidecar_why or f"the sidecar records {str(sidecar_sha)[:12]}…"
            failures.append(f"advanced_oos_meta.json digest does not match the active artifact ({detail})")

        # oos_accuracy must not be null for the active production model
        if meta.get("oos_accuracy") is None:
            failures.append(
                f"{meta_path.name} has oos_accuracy=null — "
                "meta is not reconciled with the 50-year OOS run. "
                "Run: python ml/train_advanced.py --years 50 --oos-years 4 --stacking"
            )
    else:
        failures.append(
            f"{meta_path.name} not found at {meta_path} — the active artifact has no sidecar recording its measurements"
        )

    evidence_path = meta_path.parent / "trade_evidence.json"
    if ci_quarantine and evidence_path.exists():
        # Integrity, not quality. A ledger that exists must RECONCILE and must
        # bind the artifact — a fabricated one is a failure in any mode. Whether
        # its Sharpe clears the gate is a quality judgement, and quarantine mode
        # does not make quality judgements (see the Sharpe block above).
        #
        # `metrics` is empty only when validation never got as far as computing a
        # Sharpe: unreadable, unbound, a non-reconciling row, a missing
        # annualisation factor. That is the integrity test.
        _passed, reason, metrics = validate_trade_evidence(
            evidence_path,
            entry.get("sha256", ""),
            require_realized=False,
            expected_horizon=entry.get("horizon"),
        )
        if not metrics:
            failures.append(reason)
    if not ci_quarantine and _SYMLINK.is_symlink() and _SYMLINK.exists():
        passed, reason = verify_live_evidence(_SYMLINK.resolve(), meta_path, _SYMLINK)
        if not passed:
            failures.append(reason)
        else:
            _ok, _reason, metrics = validate_trade_evidence(
                evidence_path,
                entry.get("sha256", ""),
                expected_horizon=entry.get("horizon"),
            )
            if _ok and (
                n_trades != metrics["n_trades"]
                or not isinstance(sharpe, (int, float))
                or not math.isclose(sharpe, metrics["sharpe_at_recorded_cost"], rel_tol=0.005, abs_tol=0.005)
            ):
                failures.append("registry trade count or Sharpe does not match verified realized trade evidence")

    return failures


def live_cost_stress_failures(
    *,
    evidence_path: Path | None = None,
    artifact_sha256: str | None = None,
    expected_horizon: int | None = None,
) -> list[str]:
    """Hard pre-live check: the active model must stay profitable at the stress cost.

    Proposed ADR 0077 (owner request 2026-12-13, "put that rule into the code").
    Gate D's verdict is unchanged: it judges at the measured cost and only
    REPORTS the 6 bps stress. This check is the separate rule that a model must
    also make money at ``STRESS_COST_BPS`` before a live order is accepted. It is
    called by ``api.trading._check_live_deployment_gates`` on every real-broker
    order, after ``verify()``.

    It reads the same artifact-bound, realised trade ledger ``verify()`` reads.
    Anything it cannot measure is a refusal, never a pass: no registry, no
    ledger, a reconstruction instead of realised fills, a ledger that does not
    reconcile, or no measured cost. Returns refusals; empty means it passed.
    """
    from ml.trade_costs import STRESS_COST_BPS

    if evidence_path is None or artifact_sha256 is None:
        try:
            reg = json.loads(_REGISTRY.read_text())
            entry = reg["versions"][reg["active_version"]]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return [f"{STRESS_COST_BPS:.0f} bps cost stress unmeasured — active model unreadable from registry: {exc}"]
        if artifact_sha256 is None:
            artifact_sha256 = str(entry.get("sha256", ""))
        if expected_horizon is None:
            expected_horizon = entry.get("horizon")
        if evidence_path is None:
            served = _SYMLINK.resolve() if _SYMLINK.is_symlink() and _SYMLINK.exists() else None
            meta_path = _sidecar_for(served) if served is not None else _META
            evidence_path = meta_path.parent / "trade_evidence.json"

    _ok, reason, metrics = validate_trade_evidence(evidence_path, artifact_sha256, expected_horizon=expected_horizon)
    if "stress_profitable" not in metrics:
        return [f"{STRESS_COST_BPS:.0f} bps cost stress unmeasured — {reason}"]
    if metrics["stress_profitable"] is not True:
        return [
            f"the active model loses money at the {metrics['stress_cost_bps']:.2f} bps stress cost "
            f"(mean net {metrics['stress_mean_net_return']:+.6f} per trade, Sharpe "
            f"{metrics['stress_sharpe']:.4f}); a model must stay profitable at "
            f"{metrics['stress_cost_bps']:.2f} bps before it trades live"
        ]
    return []


def _cost_line(entry: dict) -> str:
    """Gate D's Sharpe at the measured cost and at the stress cost, always printed."""
    evidence = _TRADE_EVIDENCE
    _ok, reason, metrics = validate_trade_evidence(
        evidence, entry.get("sha256", ""), require_realized=False, expected_horizon=entry.get("horizon")
    )
    if "stress_sharpe" not in metrics:
        return f"[verify_model] cost check: Unmeasured — {reason}"
    return (
        f"[verify_model] cost check: Sharpe {metrics['sharpe']:.4f} at {metrics['charged_cost_bps']:.2f} bps "
        f"(ledger records {metrics['sharpe_at_recorded_cost']:.4f} at {metrics['recorded_cost_bps']:.2f} bps; "
        "gate needs 1.0) | "
        f"stress at {metrics['stress_cost_bps']:.2f} bps: Sharpe {metrics['stress_sharpe']:.4f}, "
        f"mean net {metrics['stress_mean_net_return']:+.6f} "
        f"({'profitable' if metrics['stress_profitable'] else 'NOT profitable'}; not gated here, required before live orders)"
    )


def main(argv: list[str] | None = None) -> int:
    args = [] if argv is None else argv
    ci_quarantine = args == ["--ci-quarantine"]
    if args and not ci_quarantine:
        print("usage: python -m ml.verify_model [--ci-quarantine]", file=sys.stderr)
        return 2
    failures = verify(ci_quarantine=ci_quarantine)
    if not failures:
        reg = json.loads(_REGISTRY.read_text())
        active_key = reg["active_version"]
        entry = reg["versions"][active_key]
        print(
            f"[verify_model] {'PAPER QUARANTINE (no live evidence)' if ci_quarantine else 'OK'} — active={active_key} "
            f"sharpe={entry.get('sharpe')} "
            f"n_trades={entry.get('n_trades')} "
            f"horizon={entry.get('horizon')} "
            f"state={entry.get('state')}"
        )
        print(_cost_line(entry))
        return 0
    else:
        print("[verify_model] FAILED:", file=sys.stderr)
        for i, msg in enumerate(failures, 1):
            print(f"  [{i}] {msg}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
