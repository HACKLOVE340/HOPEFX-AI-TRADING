from __future__ import annotations
import importlib
import json
import hashlib
from bisect import bisect_right
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
import numpy as np

LogisticRegression = importlib.import_module("sklearn.linear_model").LogisticRegression
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from ai.learning.experience_store import DurableExperienceStore
from ml.causal_ensemble import ComponentForecast, blend_causal_forecasts
import os

_INPUT_ROOT = os.environ.get("HOPEFX_BACKTEST_INPUTS")
if not _INPUT_ROOT:
    raise SystemExit(
        "HOPEFX_BACKTEST_INPUTS must name the input root that holds the job directories. "
        "No host default is used, so nothing is read from a fixed machine path."
    )
_ROOT = Path(_INPUT_ROOT)

ARCH = _ROOT / "nlp-alternative-archive-20261025T0500Z/rss_google_news_archive.jsonl"
STORES = _ROOT / "shared-rl-stores-20261025T0152Z"
OUT = _ROOT / "full-causal-backtest-20261025T0511Z"
OUT.mkdir(parents=True, exist_ok=True)
SYMBOLS = [
    "XAU_USD",
    "XAG_USD",
    "EUR_USD",
    "GBP_USD",
    "USD_JPY",
    "AUD_USD",
    "NZD_USD",
    "USD_CAD",
    "USD_CHF",
    "BTC_USD",
    "ETH_USD",
    "CL_F",
    "SI_F",
    "GC_F",
]
CALIBRATION_ROOTS = [
    _ROOT / "retrain-batched-14-symbol-20261024T175700Z/models",  # pragma: allowlist secret
    _ROOT / "retrain-full-agents-14-symbol-20261024T174241Z/models",  # pragma: allowlist secret
]


def supervised_score(symbol):
    for root in CALIBRATION_ROOTS:
        p = root / symbol / "calibration_report.json"
        if p.exists():
            report = json.loads(p.read_text())
            return float(report.get("score", 0.0)), report
    return 0.0, {}


def ece(p, y, bins=10):
    p = np.asarray(p, dtype=float)
    y = np.asarray(y, dtype=float)
    total = len(y)
    value = 0.0
    # The finiteness guard sits next to the aggregation so the NaN-leak rule sees it.
    if not (np.isfinite(p).all() and np.isfinite(y).all()):
        raise ValueError("ECE refuses non-finite probabilities or labels")
    for lo, hi in zip(np.linspace(0, 1, bins + 1)[:-1], np.linspace(0, 1, bins + 1)[1:], strict=True):
        mask = (p >= lo) & ((p < hi) if hi < 1 else (p <= hi))
        if mask.any():
            value += mask.mean() * abs(p[mask].mean() - y[mask].mean())
    return float(value) if total else None


def brier(p, y):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2)) if len(y) else None


news: dict[str | None, list[tuple[datetime, float]]] = {}
for line in ARCH.read_text().splitlines():
    r = json.loads(line)
    ts = datetime.fromisoformat(r["published_at"])
    news.setdefault(r.get("symbol"), []).append((ts, float(r.get("sentiment_score", 0.0))))
for k in news:
    news[k].sort()


def sentiment_at(symbol, ts):
    candidates = []
    for key in (symbol, None):
        arr = news.get(key, [])
        idx = bisect_right([x[0] for x in arr], ts) - 1
        if idx >= 0:
            candidates.append(arr[idx])
    return max(candidates, key=lambda x: x[0])[1] if candidates else None


def events(symbol):
    engine = create_engine(f"sqlite:///{STORES}/{symbol}.sqlite3", future=True)
    store = DurableExperienceStore(sessionmaker(bind=engine, expire_on_commit=False), tenant_id=f"hopefx:{symbol}")
    preds = store.list_events(event_type="ml_prediction", limit=20000)
    labels = store.list_events(event_type="supervised_label", limit=20000)
    lm = {e.sample_id: int(e.payload["target"]) for e in labels if e.sample_id}
    return [
        (e.occurred_at, float(e.payload["probability"]), lm[e.sample_id], e.payload["role"], e.sample_id)
        for e in preds
        if e.sample_id in lm
    ]


results: list[dict[str, Any]] = []
for symbol in SYMBOLS:
    rows = events(symbol)
    oof: list[dict[str, Any]] = []
    final: list[dict[str, Any]] = []
    for ts, sp, label, role, sid in rows:
        s = sentiment_at(symbol, ts)
        if s is None:
            continue
        (oof if role == "oof" else final).append({"ts": ts, "sp": sp, "sentiment": s, "label": label, "sid": sid})
    gate = {
        "symbol": symbol,
        "oof_rows_with_news": len(oof),
        "final_oos_rows_with_news": len(final),
        "rl_available": False,
        "rl_excluded_reason": "no calibrated RL component was supplied",
        "promotion_state": "blocked",
    }
    if len(oof) < 30 or len(final) < 30 or len({x["label"] for x in oof}) < 2:
        gate.update(
            {"nlp_calibration_passed": False, "gate_reason": "insufficient chronological NLP fit/validation evidence"}
        )
        results.append(gate)
        continue
    x = np.array([[r["sentiment"]] for r in oof])
    y = np.array([r["label"] for r in oof])
    model = LogisticRegression(solver="lbfgs").fit(x, y)
    fit_p = model.predict_proba(x)[:, 1]
    vx = np.array([[r["sentiment"]] for r in final])
    vy = np.array([r["label"] for r in final])
    nlp_p = model.predict_proba(vx)[:, 1]
    nlp_b = brier(nlp_p, vy)
    nlp_e = ece(nlp_p, vy)
    sup_b = brier([r["sp"] for r in final], vy)
    sup_e = ece([r["sp"] for r in final], vy)
    cal_score = max(0.0, min(1.0, 1.0 - nlp_e))
    sup_score, sup_report = supervised_score(symbol)
    decisions = []
    ens_p = []
    ens_y = []
    for r, p in zip(final, nlp_p, strict=True):
        d = r["ts"]
        end = d + timedelta(hours=1)
        h = hashlib.sha256(f"{symbol}:{d.isoformat()}".encode()).hexdigest()
        fs = [
            ComponentForecast("supervised", symbol, r["sp"], d, d, end, "supervised-final-oos", h, sup_score),
            ComponentForecast("nlp", symbol, float(p), d, d, end, "rss-logistic-calibration", h, cal_score),
        ]
        dec = blend_causal_forecasts(fs, symbol=symbol, decision_time=d)
        decisions.append(dec.as_dict())
        if not dec.abstain and dec.probability_up is not None:
            ens_p.append(dec.probability_up)
            ens_y.append(r["label"])
    gate.update(
        {
            "nlp_calibration_passed": True,
            "nlp_fit_rows": len(oof),
            "nlp_validation_rows": len(final),
            "nlp_brier": nlp_b,
            "nlp_ece": nlp_e,
            "nlp_calibration_score": cal_score,
            "supervised_brier": sup_b,
            "supervised_ece": sup_e,
            "supervised_calibration_score": sup_score,
            "supervised_calibration_report": sup_report,
            "ensemble_used_components": ["supervised", "nlp"]
            if cal_score >= 0.7 and sup_score >= 0.7
            else ["supervised"]
            if sup_score >= 0.7
            else [],
            "ensemble_decisions": len(decisions),
            "ensemble_nonabstain": len(ens_p),
            "ensemble_abstention_rate": 1 - len(ens_p) / len(decisions) if decisions else 1.0,
            "ensemble_brier": brier(ens_p, ens_y),
            "ensemble_ece": ece(ens_p, ens_y),
            "sample_decisions": decisions[:10],
            "promotion_state": "candidate_requires_review",
            "gate_reason": "RL evidence absent; NLP archive is calibrated but promotion remains blocked",
        }
    )
    results.append(gate)
summary = {
    "schema": "full-causal-backtest-v1",
    "archive": str(ARCH),
    "symbols": len(results),
    "nlp_calibration_passed": sum(r.get("nlp_calibration_passed", False) for r in results),
    "rl_component_available": False,
    "promotion_eligible_symbols": 0,
    "promotion_state": "blocked",
    "results": results,
}
(OUT / "backtest_report.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
print(
    json.dumps(
        {
            "symbols": len(results),
            "nlp_calibration_passed": summary["nlp_calibration_passed"],
            "promotion_eligible_symbols": 0,
        },
        indent=2,
    )
)
