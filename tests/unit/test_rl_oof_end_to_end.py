"""End-to-end: real bundle -> real persisted store -> generator CLI -> validator CLI.

Unlike the unit tests, this runs the production path: build_shared_learning_bundle
persists through DurableExperienceStore into a per-symbol SQLite store, and the
generator reads that store back. It uses synthetic H1 candles, so it proves the
plumbing and the timing invariants, not any model performance.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[2]
REVISION = "8747ce52c8c55829e085c1b0de085b0b137681b"  # pragma: allowlist secret  (public git commit hash)


def _candles(n: int = 600) -> list[dict]:
    rng = np.random.default_rng(7)
    closes = 100 + np.cumsum(rng.normal(0, 2.0, n))
    opens = np.concatenate([[closes[0]], closes[:-1]])
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        {
            "timestamp": (t0 + timedelta(hours=i)).isoformat(),
            "open": float(opens[i]),
            "high": float(max(opens[i], closes[i]) + 0.5),
            "low": float(min(opens[i], closes[i]) - 0.5),
            "close": float(closes[i]),
            "volume": 1000.0,
        }
        for i in range(n)
    ]


@pytest.fixture(scope="module")
def persisted(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from ai.learning.experience_store import DurableExperienceStore
    from database.models import Base
    from ml.shared_learning import build_shared_learning_bundle_from_candles

    tmp = tmp_path_factory.mktemp("e2e")
    bundle = build_shared_learning_bundle_from_candles(
        _candles(),
        tenant_id="hopefx:XAU_USD",
        symbol="XAU_USD",
        timeframe="H1",
        code_revision=REVISION,
        artifact_dir=tmp / "art",
        horizon_bars=1,
        min_move_atr=0.25,
        n_folds=5,
    )
    db = tmp / "XAU_USD.sqlite3"
    engine = create_engine(f"sqlite:///{db}", future=True)
    Base.metadata.create_all(engine)
    store = DurableExperienceStore(sessionmaker(bind=engine, expire_on_commit=False), tenant_id="hopefx:XAU_USD")
    pb = store.persist_bundle(bundle)
    return tmp, db, pb.manifest_id


def test_generator_then_validator_on_a_persisted_bundle(persisted) -> None:
    tmp, db, manifest_id = persisted
    out = tmp / "oof"
    gen = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts" / "generate_rl_oof_predictions.py"),
            "--sqlite",
            str(db),
            "--tenant",
            "hopefx:XAU_USD",
            "--dataset",
            manifest_id,
            "--symbol",
            "XAU_USD",
            "--timeframe",
            "H1",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert gen.returncode == 0, gen.stderr[-800:]
    records_path = out / "rl_oof_predictions.jsonl"
    manifest_path = out / "rl_oof_manifest.json"
    records = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines()]
    assert len(records) > 0

    # Record-level timing: a record is available no later than its own decision.
    for rec in records:
        assert rec["available_at"] <= rec["decision_timestamp"]
        assert rec["candidate_only"] is True

    val_out = out / "validation.json"
    val = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts" / "validate_rl_oof_evidence.py"),
            "--records",
            str(records_path),
            "--manifest",
            str(manifest_path),
            "--out",
            str(val_out),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    report = json.loads(val_out.read_text(encoding="utf-8"))
    assert val.returncode == 0, report["failures"]
    assert report["status"] in ("pass", "pass_with_warnings")
    assert report["failures"] == []
    # The persisted source stamps are at bar open, so the validator must say so.
    assert any("stamped available before their bar closed" in w for w in report["warnings"])
