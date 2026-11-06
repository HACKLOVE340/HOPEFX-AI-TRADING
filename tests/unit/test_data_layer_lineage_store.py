from __future__ import annotations

from datetime import datetime, timezone

from data_layer.lineage.store import DataLineageStore
from data_layer.types import FeedSource, GoldTick


def test_lineage_store_flushes_and_queries_tick_records(tmp_path, monkeypatch) -> None:
    import data_layer.lineage.store as lineage_module

    monkeypatch.setattr(lineage_module, "_DB_URL", "")
    store = DataLineageStore(tmp_path / "lineage.sqlite")
    store.start()
    try:
        tick = GoldTick(
            symbol="XAU_USD",
            timestamp=datetime(2026, 10, 30, tzinfo=timezone.utc),
            bid=2700.0,
            ask=2700.4,
            mid=2700.2,
            source=FeedSource.METALS_DEV,
        )
        store.record_tick(tick)

        assert store.flush() == 1
        records = store.query(record_type="TICK", symbol="XAU_USD")
        assert len(records) == 1
        assert records[0]["lineage_id"] == tick.lineage_id
        assert records[0]["payload"]["source"] == FeedSource.METALS_DEV.value
    finally:
        store.stop()
