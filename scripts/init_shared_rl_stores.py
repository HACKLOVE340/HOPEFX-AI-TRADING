"""Initialize empty tenant-scoped SQLite stores for offline shared-RL candidates.

This creates schemas only. It deliberately does not register a dataset manifest:
a manifest is valid only after source candles, feature rows, OOF predictions,
labels, and their immutable hashes have been persisted together.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.learning.experience_store import DurableExperienceStore
from database.models import Base

DEFAULT_SYMBOLS = (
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
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    stores = []
    for symbol in DEFAULT_SYMBOLS:
        database = args.output / f"{symbol}.sqlite3"
        engine = create_engine(f"sqlite:///{database}", future=True)
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        store = DurableExperienceStore(factory, tenant_id=f"hopefx:{symbol}")
        stores.append(
            {
                "symbol": symbol,
                "tenant_id": store.tenant_id,
                "database": str(database),
                "manifests": 0,
                "events": 0,
                "status": "initialized",
            }
        )
    inventory = {
        "schema": "shared-rl-store-inventory-v1",
        "stores": stores,
        "shared_learning_manifests": 0,
        "candidate_rl_manifests": 0,
        "training_state": "ready_for_persisted_bundle",
        "promotion_state": "blocked",
    }
    (args.output / "store_inventory.json").write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(inventory, indent=2))


if __name__ == "__main__":
    main()
