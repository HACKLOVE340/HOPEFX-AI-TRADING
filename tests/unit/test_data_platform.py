"""Big-data processing, warehouse and lake primitives (crosswalk 3.15.04/05/06)."""

from __future__ import annotations

import json
import random

import pytest

from ai.data_platform.bigdata import chunks, external_groupby, iter_rows
from ai.data_platform.lake import CommitConflict, DataLake, SchemaError
from ai.data_platform.warehouse import BatchAlreadyLoaded, Warehouse


def test_external_groupby_matches_in_memory_and_bounds_chunks(tmp_path):
    rng = random.Random(0)
    rows = [{"k": f"g{rng.randrange(50)}", "v": rng.random()} for _ in range(5000)]
    rows.insert(10, {"k": "bad", "v": "nan?"})
    path = tmp_path / "rows.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out, stats = external_groupby(iter_rows(path), key="k", value="v", partitions=4, chunk_rows=300, workdir=tmp_path)
    expect: dict[str, list[float]] = {}
    for r in rows:
        if r["k"] != "bad":
            expect.setdefault(r["k"], []).append(r["v"])
    assert set(out) == set(expect)
    for k, vs in expect.items():
        assert out[k]["count"] == len(vs) and out[k]["sum"] == pytest.approx(sum(vs))
        assert out[k]["max"] == max(vs) and out[k]["mean"] == pytest.approx(sum(vs) / len(vs))
    assert stats.rows == 5001 and stats.max_chunk_rows == 300 and len(stats.bad_rows) == 1
    assert list(tmp_path.iterdir()) == [path]  # spill files cleaned up


def test_csv_rows_and_chunking(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("k,v\na,1\nb,2\na,3\n")
    out, _ = external_groupby(iter_rows(p), key="k", value="v", partitions=2, chunk_rows=1)
    assert out["a"]["sum"] == 4.0 and [len(c) for c in chunks(range(5), 2)] == [2, 2, 1]


def _wh():
    wh = Warehouse()
    wh.define_dimension("instrument", "symbol", ["venue"])
    wh.define_fact("fill", {"symbol": "instrument"}, ["qty"])
    return wh


def test_scd2_history_and_as_of_fact_keys():
    wh = _wh()
    assert (
        wh.upsert_dimension("instrument", [{"symbol": "XAUUSD", "venue": "A"}], as_of="2026-01-01", batch_id="d1") == 1
    )
    assert (
        wh.upsert_dimension("instrument", [{"symbol": "XAUUSD", "venue": "A"}], as_of="2026-02-01", batch_id="d2") == 0
    )
    assert (
        wh.upsert_dimension("instrument", [{"symbol": "XAUUSD", "venue": "B"}], as_of="2026-03-01", batch_id="d3") == 1
    )
    wh.load_facts(
        "fill",
        [
            {"symbol": "XAUUSD", "event_time": "2026-02-15", "qty": 1},
            {"symbol": "XAUUSD", "event_time": "2026-03-15", "qty": 2},
        ],
        batch_id="f1",
    )
    rows = wh.query(
        "SELECT d.venue, SUM(f.qty) FROM fact_fill f JOIN dim_instrument d ON d.sk=f.symbol_sk GROUP BY d.venue ORDER BY 1"
    )
    assert rows == [("A", 1.0), ("B", 2.0)]
    assert wh.query("SELECT COUNT(*) FROM dim_instrument") == [(2,)]


def test_batches_are_idempotent_and_queries_read_only():
    wh = _wh()
    wh.upsert_dimension("instrument", [{"symbol": "X", "venue": "A"}], as_of="2026-01-01", batch_id="d1")
    wh.load_facts("fill", [{"symbol": "X", "event_time": "2026-02-01", "qty": 1}], batch_id="f1")
    with pytest.raises(BatchAlreadyLoaded):
        wh.load_facts("fill", [{"symbol": "X", "event_time": "2026-02-01", "qty": 1}], batch_id="f1")
    assert wh.query("SELECT SUM(qty) FROM fact_fill") == [(1.0,)]
    with pytest.raises(KeyError):  # no dimension version yet at that time
        wh.load_facts("fill", [{"symbol": "X", "event_time": "2025-01-01", "qty": 1}], batch_id="f2")
    for bad in ("DELETE FROM fact_fill", "SELECT 1; DROP TABLE fact_fill"):
        with pytest.raises(PermissionError):
            wh.query(bad)
    with pytest.raises(ValueError):
        wh.define_dimension("x; drop", "k", [])


def test_lake_raw_zone_is_content_addressed(tmp_path):
    lake = DataLake(tmp_path)
    d = lake.put_raw(b"hello")
    assert lake.put_raw(b"hello") == d and lake.get_raw(d) == b"hello"
    assert len(list((tmp_path / "raw").iterdir())) == 1
    (tmp_path / "raw" / d).write_bytes(b"tampered")
    with pytest.raises(ValueError):
        lake.get_raw(d)


def test_lake_tables_time_travel_partition_and_schema(tmp_path):
    lake = DataLake(tmp_path)
    lake.create_table("bars", {"day": "str", "close": "float"}, partition_by="day")
    v2 = lake.append("bars", [{"day": "d1", "close": 1.0}, {"day": "d2", "close": 2.0}])
    with pytest.raises(SchemaError):
        lake.append("bars", [{"day": "d3", "close": "x"}])
    with pytest.raises(SchemaError):
        lake.append("bars", [{"day": "d3", "close": 1.0, "extra": 1}])
    v3 = lake.evolve("bars", {"volume": "int"})
    v4 = lake.append("bars", [{"day": "d3", "close": 3.0, "volume": 7}])
    assert (v2, v3, v4) == (2, 3, 4)
    assert len(list(lake.read("bars", version=2))) == 2
    now = list(lake.read("bars"))
    assert len(now) == 3 and {r["volume"] for r in now} == {None, 7}
    assert [r["close"] for r in lake.read("bars", where={"day": "d2"})] == [2.0]
    with pytest.raises(SchemaError):
        lake.evolve("bars", {"close": "str"})
    assert [h["op"] for h in lake.history("bars")] == ["create", "append", "evolve", "append"]
    stale = lake._log("bars")[:3]  # a writer that read the log before v4 was committed
    lake._log = lambda _t: stale  # type: ignore[method-assign]
    with pytest.raises(CommitConflict):
        lake._commit("bars", {"op": "x", "add": []})


def test_lake_refuses_escape(tmp_path):
    lake = DataLake(tmp_path / "lake")
    with pytest.raises(ValueError):
        lake.create_table("../x", {"a": "str"})
    with pytest.raises(ValueError):
        lake.get_raw("../../etc/passwd")
