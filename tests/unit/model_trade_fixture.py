"""Deterministic artifact-bound realized trade ledger for registry tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def bind_trades(registry_path: Path, artifact: Path, *, n: int = 700) -> None:
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    ledger = {
        "model_sha256": digest,
        "annualization_factor": 10,
        "symbols": [
            {
                "symbol": "XAUUSD",
                "trades": [
                    {
                        "id": str(i),
                        "raw_return": 0.00125 if i % 2 else -0.00075,
                        "cost_return": 0.0001,
                        "net_return": 0.00115 if i % 2 else -0.00085,
                    }
                    for i in range(n)
                ],
            }
        ],
    }
    (registry_path.parent / "trade_evidence.json").write_text(json.dumps(ledger))
