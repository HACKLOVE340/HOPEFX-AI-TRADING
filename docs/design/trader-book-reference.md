# Trader order book: reference

Status: reference for the trader workspace book. Decision recorded 2026-10-21 by the owner, who asked for a better source than the Kraken features page, which returned "Page not found".

## Source used

- Kraken Desktop, "Ladder trading" (support article, last updated 2025-08-19): https://support.kraken.com/articles/ladder-trading-on-kraken-desktop

Read and checked on 2026-10-21. What it establishes for our book:

- A ladder shows price levels vertically, with bid volume and ask volume at each level.
- The bid column shows resting buy volume, and the ask column shows resting sell volume.
- The price column is a grouping of levels, with an adjustable price increment.
- A "volume at price" column shows the most recently traded quantity at each level.
- The user's own working orders appear in their own column.

What it does not establish, so we do not claim it:

- Exact refresh rates, depth limits, or how the exchange sorts ties.
- Any Kraken API or feed behaviour. The article is about the desktop product only.

## Mapping to our trader book

| Column | Meaning | Source in our system |
|---|---|---|
| My orders | Working orders at this price | Order store, filtered by symbol |
| Bid qty | Resting buy size at price | Order book feed, bid side |
| Price | Level, grouped by tick | Instrument tick size |
| Ask qty | Resting sell size at price | Order book feed, ask side |
| Traded qty | Last traded size at price | Trade tape |

Rules:

- Bid and ask are never inferred from the last price. If the feed is missing, the column shows "no data", not zero.
- The best bid and best ask are highlighted; the last price row is marked.
- Each row is clickable to prefill the ticket, with the order type switched to limit.

## Not yet done

- The book is not built to this spec yet. The current trader terminal has a book view, which must be checked against this table.
- Our feed's depth and update rate are not measured here.
