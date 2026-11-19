"""Deterministic artifact-bound realized trade ledger for registry tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def bind_trades(registry_path: Path, artifact: Path, *, n: int = 700) -> None:
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    ledger = {
        "model_sha256": digest,
        # These fixtures stand in for a promoted model, so the ledger must claim
        # to be a record of realised fills. An unlabelled one is now refused for
        # want of a kind, and a promotion fixture that cannot promote would fail
        # every registry test for a reason unrelated to what it asserts.
        "evidence_kind": "realized_trades",
        # F268: the gate now also asks WHOSE fills these were. These stand in for a
        # promoted model, so they must claim a plane; `paper_broker` is the honest
        # one for a fixture, and the point of this fixture is to let registry tests
        # test the registry rather than the provenance rules.
        "evidence_plane": "paper_broker",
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
