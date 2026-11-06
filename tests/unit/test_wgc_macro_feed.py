"""WGC macro feed type-boundary regressions; no network calls are made."""

from __future__ import annotations

from datetime import datetime, timezone
import sys
import types
from types import SimpleNamespace

import pandas as pd
import pytest


def test_wgc_injection_preserves_datetime_index(monkeypatch: pytest.MonkeyPatch) -> None:
    from data_layer.feeds.macro.wgc import WGCFeed
    from ml.macro_store import macro_store

    updates: list[tuple[str, object, float]] = []
    monkeypatch.setattr(
        macro_store,
        "update",
        lambda name, as_of, value: updates.append((name, as_of, value)),
    )
    timestamp = datetime(2026, 3, 1, tzinfo=timezone.utc)

    injected = WGCFeed().inject_into_macro_store({"wgc_test": pd.Series([12.5], index=[timestamp])})

    assert injected == 1
    assert updates == [("wgc_test", timestamp, 12.5)]


def test_wgc_injection_rejects_non_date_index(monkeypatch: pytest.MonkeyPatch) -> None:
    from data_layer.feeds.macro.wgc import WGCFeed
    from ml.macro_store import macro_store

    updates: list[tuple[str, object, float]] = []
    monkeypatch.setattr(
        macro_store,
        "update",
        lambda name, as_of, value: updates.append((name, as_of, value)),
    )

    injected = WGCFeed().inject_into_macro_store({"wgc_test": pd.Series([12.5], index=[object()])})

    assert injected == 0
    assert updates == []


@pytest.mark.asyncio
async def test_requests_fallback_rejects_non_text_response(monkeypatch: pytest.MonkeyPatch) -> None:
    from data_layer.feeds.macro.wgc import WGCFeed

    requests_stub = types.ModuleType("requests")
    requests_stub.__dict__["get"] = lambda *args, **kwargs: SimpleNamespace(status_code=200, text=object())
    monkeypatch.setitem(sys.modules, "aiohttp", None)
    monkeypatch.setitem(sys.modules, "requests", requests_stub)

    body = await WGCFeed()._fetch_url("https://example.invalid/wgc.csv")

    assert body is None
