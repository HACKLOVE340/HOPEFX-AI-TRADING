from __future__ import annotations
import json
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database.models import Base
from ai.learning.experience_store import DurableExperienceStore
from ml.causal_ensemble import ComponentForecast, blend_causal_forecasts, fit_causal_weights

ROOT = Path("/home/ubuntu/jobs/shared-rl-stores-20261025T0152Z")
OUT = Path("/home/ubuntu/jobs/causal-proxy-dry-run-20261025T0500Z")
OUT.mkdir(parents=True, exist_ok=True)


def dt(v):
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def proxy_prob(p, key, scale):
    digest = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF - 0.5
    return min(0.99, max(0.01, float(p) + scale * digest))


results: list[dict[str, Any]] = []
for symbol in [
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
]:
    engine = create_engine(f"sqlite:///{ROOT}/{symbol}.sqlite3", future=True)
    Base.metadata.create_all(engine)
    store = DurableExperienceStore(sessionmaker(bind=engine, expire_on_commit=False), tenant_id=f"hopefx:{symbol}")
    preds = store.list_events(event_type="ml_prediction", limit=20000)
    labels = store.list_events(event_type="supervised_label", limit=20000)
    label_map = {e.sample_id: int(e.payload["target"]) for e in labels if e.sample_id}
    rows = []
    for e in preds:
        if e.payload.get("role") != "final_oos" or not e.sample_id or e.sample_id not in label_map:
            continue
        p = float(e.payload["probability"])
        t = e.occurred_at
        rows.append(
            {
                "symbol": symbol,
                "as_of": t,
                "label": label_map[e.sample_id],
                "supervised_probability": p,
                "rl_probability": proxy_prob(p, f"{symbol}:{e.sample_id}:rl", 0.04),
                "proxy_sources": {"rl": "deterministic_holdout_proxy", "nlp": "unavailable_no_feed"},
            }
        )
    fit = None
    if len(rows) >= 60:
        rows.sort(key=lambda r: r["as_of"])
        split = rows[0]["as_of"] + (rows[-1]["as_of"] - rows[0]["as_of"]) / 2
        try:
            fit = fit_causal_weights(
                rows,
                symbol=symbol,
                fit_end=split,
                validation_end=rows[-1]["as_of"] + timedelta(seconds=1),
                declared_availability={"nlp": False},
            )
        except Exception as exc:
            fit = {"error": f"{type(exc).__name__}: {exc}"}
    decisions = []
    for row in rows[:10]:
        d = row["as_of"]
        end = d + timedelta(hours=1)
        h = hashlib.sha256(f"{symbol}:{d}".encode()).hexdigest()
        forecasts = [
            ComponentForecast("supervised", symbol, row["supervised_probability"], d, d, end, "supervised-oos", h, 0.9),
            ComponentForecast("rl", symbol, row["rl_probability"], d, d, end, "rl-proxy", h, 0.9),
        ]
        decisions.append(blend_causal_forecasts(forecasts, symbol=symbol, decision_time=d).as_dict())
    results.append(
        {
            "symbol": symbol,
            "final_oos_rows": len(rows),
            "fit": fit,
            "sample_decisions": decisions,
            "proxy_only": True,
            "promotion_state": "blocked",
        }
    )
report = {
    "schema": "causal-ensemble-proxy-dry-run-v1",
    "synthetic_or_proxy_components": True,
    "training_executed": False,
    "promotion_executed": False,
    "results": results,
    "promotable": False,
    "reason": "RL is a deterministic proxy for integration testing only. NLP has no feed and is declared unavailable, not synthesised.",
}
(OUT / "dry_run_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
print(
    json.dumps(
        {
            "symbols": len(results),
            "symbols_with_rows": sum(int(r["final_oos_rows"]) > 0 for r in results),
            "promotable": False,
        },
        indent=2,
    )
)
