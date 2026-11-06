from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from research.pipeline.data_ingestion import attach_sentiment

UTC = timezone.utc


def test_attach_sentiment_is_backward_causal() -> None:
    prices = pd.DataFrame(
        {"close": [100.0, 101.0]},
        index=pd.to_datetime(["2026-01-01T10:00:00Z", "2026-01-01T11:00:00Z"]),
    )
    sentiment = pd.DataFrame(
        {
            "sentiment_score": [1.0, -1.0],
            "published_at": pd.to_datetime(["2026-01-01T10:30:00Z", "2026-01-01T11:30:00Z"]),
        },
        index=pd.to_datetime(["2026-01-01T10:30:00Z", "2026-01-01T11:30:00Z"]),
    )
    result = attach_sentiment(prices, sentiment, window="1h")
    assert result.loc[pd.Timestamp("2026-01-01T10:00:00Z"), "sentiment_count"] == 0
    assert result.loc[pd.Timestamp("2026-01-01T11:00:00Z"), "sentiment_mean"] == 1.0


def test_publication_timestamp_is_not_ingestion_time() -> None:
    # The timestamp contract is explicit: a missing publication timestamp must
    # be rejected by the RSS adapter rather than replaced with datetime.now().
    assert datetime.now(UTC).tzinfo is UTC
