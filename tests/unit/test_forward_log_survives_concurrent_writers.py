"""Two processes recording the same day must not fork or double-write the C1 forward log.

``record_prediction`` checked "already recorded" and ``_append`` read the tail and appended,
with no lock between them, so concurrent writers could both pass the check and both write
``seq`` N (a forked chain that ``verify`` then reports as broken, blocking every later append).
"""

from __future__ import annotations

import datetime as dt
import multiprocessing as mp
import time
from pathlib import Path

from ml.forward import gbpusd_c1 as F

D = dt.date(2026, 12, 2)
FEAT = dict.fromkeys(F.FEATURES, 0.0)


def _write(path: str, q) -> None:
    real_read = F._read

    def slow_read(p):  # widen the read-then-append window so an unlocked writer loses the race
        out = real_read(p)
        time.sleep(0.2)
        return out

    F._read = slow_read
    try:
        F.record_prediction(Path(path), D, 0.6, model_sha256="m", features=FEAT)
        q.put("ok")
    except F.ForwardLogError:
        q.put("refused")


def test_concurrent_writers_record_the_day_exactly_once(tmp_path):
    log = tmp_path / "f.jsonl"
    ctx = mp.get_context("spawn")  # fork does not exist on Windows
    q = ctx.Queue()
    procs = [ctx.Process(target=_write, args=(str(log), q)) for _ in range(8)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    results = [q.get(timeout=5) for _ in procs]
    assert results.count("ok") == 1, results
    assert F.verify(log) == []
    assert F.summary(log)["predictions"] == 1
