from __future__ import annotations
import importlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from typing import Any

feedparser = importlib.import_module("feedparser")

OUT = Path("/home/ubuntu/jobs/nlp-alternative-archive-20261025T0500Z")
OUT.mkdir(parents=True, exist_ok=True)
queries = {
    "XAU_USD": "gold price forex",
    "XAG_USD": "silver price forex",
    "EUR_USD": "EUR USD forex",
    "GBP_USD": "GBP USD forex",
    "USD_JPY": "USD JPY forex",
    "AUD_USD": "AUD USD forex",
    "NZD_USD": "NZD USD forex",
    "USD_CAD": "USD CAD forex",
    "USD_CHF": "USD CHF forex",
    "BTC_USD": "Bitcoin BTC USD crypto",
    "ETH_USD": "Ethereum ETH USD crypto",
    "CL_F": "WTI crude oil futures",
    "SI_F": "silver futures",
    "GC_F": "gold futures",
}
feeds = {
    "marketwatch": "https://feeds.marketwatch.com/marketwatch/topstories/",
    "investing": "https://www.investing.com/rss/news.rss",
    "yahoo": "https://finance.yahoo.com/news/rssindex",
}
pos = {
    "surge",
    "rally",
    "gain",
    "rise",
    "jump",
    "beat",
    "record",
    "high",
    "profit",
    "growth",
    "strong",
    "bullish",
    "upgrade",
    "buy",
    "positive",
    "outperform",
    "exceed",
    "boom",
    "recover",
    "rebound",
}
neg = {
    "fall",
    "drop",
    "plunge",
    "crash",
    "loss",
    "miss",
    "low",
    "weak",
    "bearish",
    "downgrade",
    "sell",
    "negative",
    "underperform",
    "decline",
    "recession",
    "fear",
    "risk",
    "warn",
    "cut",
    "layoff",
}
rows: list[dict[str, Any]] = []
errors = []


def add(entry, source, symbol=None):
    pub = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    title = str(getattr(entry, "title", "") or "").strip()
    if not pub or not title:
        return
    ts = datetime(*pub[:6], tzinfo=timezone.utc)
    words = set(title.lower().split())
    score = (len(words & pos) - len(words & neg)) / max(1, len(words & pos) + len(words & neg))
    rows.append(
        {
            "published_at": ts.isoformat(),
            "title": title,
            "summary": str(getattr(entry, "summary", "") or ""),
            "source": source,
            "url": str(getattr(entry, "link", "") or ""),
            "symbol": symbol,
            "sentiment_score": score,
            "provider": "rss_google_news" if "news.google" in source else "rss",
        }
    )


for symbol, q in queries.items():
    url = "https://news.google.com/rss/search?q=" + quote(q + " when:365d") + "&hl=en-US&gl=US&ceid=US:en"
    try:
        feed = feedparser.parse(url)
        for e in feed.entries:
            add(e, url, symbol)
    except Exception as exc:
        errors.append({"source": url, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
    time.sleep(0.3)
for name, url in feeds.items():
    try:
        feed = feedparser.parse(url)
        for e in feed.entries:
            add(e, name)
    except Exception as exc:
        errors.append({"source": name, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
unique = {}
for r in rows:
    unique[(r["published_at"], r["title"], r["url"])] = r
rows = sorted(unique.values(), key=lambda r: r["published_at"])
(OUT / "rss_google_news_archive.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
report = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "providers": ["Google News RSS", "MarketWatch RSS", "Investing.com RSS", "Yahoo Finance RSS"],
    "rows": len(rows),
    "unique_days": len({r["published_at"][:10] for r in rows}),
    "rows_by_symbol": {s: sum(r.get("symbol") == s for r in rows) for s in queries},
    "errors": errors,
    "publication_timestamps_preserved": True,
    "historical_calibration_ready": len(rows) >= 60 and len({r["published_at"][:10] for r in rows}) >= 30,
    "promotion_state": "blocked",
}
(OUT / "archive_report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
