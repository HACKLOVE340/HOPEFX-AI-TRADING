"""Gold-feed base response boundaries; no network calls are made."""

from __future__ import annotations

from typing import Any

import pytest

from data_layer.feeds.gold.base import GoldFeedBase
from data_layer.types import FeedSource, GoldTick


class _Response:
    status = 200
    headers: dict[str, str] = {}
    request_info: Any = None
    history: tuple[Any, ...] = ()

    async def __aenter__(self) -> _Response:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def json(self, *, content_type: str | None = None) -> list[object]:
        return ["unexpected", "array"]


class _Session:
    closed = False

    def get(self, *_args: object, **_kwargs: object) -> _Response:
        return _Response()


class _Feed(GoldFeedBase):
    name = FeedSource.YAHOO

    async def fetch_tick(self) -> GoldTick:
        raise NotImplementedError


@pytest.mark.asyncio
async def test_get_rejects_non_object_json_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    feed = _Feed()
    session = _Session()

    async def get_session() -> _Session:
        return session

    monkeypatch.setattr(feed, "_get_session", get_session)
    feed._min_interval_s = 0.0

    with pytest.raises(ValueError, match="object"):
        await feed._get("https://example.invalid/tick")
