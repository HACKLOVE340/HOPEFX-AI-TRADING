# 0048. Everything orderable is priced, and everything priced is orderable

- Status: accepted
- Date: 2026-11-06

## Context

ADR 0046 made the order gate equal to the broadcast set and left three feed
symbols configured but unbroadcast — `USOIL`, `NAS100`, `US30` — pinned by
name in `KNOWN_UNBROADCAST`, refused for want of a client mapping. The owner
asked to make them tradeable. Doing so honestly forced two more questions:

1. **Three normalisers, one bug.** The client slashed any six-*character*
   ticker: the WebSocket hook's `normaliseSymbol`, `toSlashPair` in
   `useInstrumentSpecs`, and `toSlashSymbol` in `lib/utils` would all turn
   `NAS100` into the nonsense pair `NAS/100` — a key no broadcast, gate or
   order matches. Only `USOIL` (5 chars) and `US30` (4) escaped, by length.
2. **The catalogue advertised what nothing can price.** It listed 17
   instruments; the feed config prices 15; `US500` and `UKOIL` had no price
   source anywhere. Under 0046's own rule — price it or refuse it — the
   catalogue was carrying two offered-but-unpriceable instruments, and any
   strip derived from the whole catalogue would have inherited them.

## Options considered

- **Map the three tickers client-side only, leave the catalogue at 17.**
  Costs: the strip (catalogue-derived) would offer `US500` and `UKOIL`, which
  the gate refuses — 0046's defect, recreated by this very feature.
- **Teach the strip an exclusion list for the two.** Costs: a new
  hand-maintained list, the exact thing 0043–0047 exist to elimininate.
- **Make the catalogue equal to the priceable set.** Costs: two instruments
  disappear from symbol search until someone configures a price source for
  them — which is the correct direction of loss.

## Decision

The chain is now equal at every link, 15 everywhere:

`config/multi_source_feed.yaml` (15) == broadcast set (15) ==
`DEFAULT_ALLOWED_SYMBOLS` and `.env.example` (15) == catalogue (15) ==
trade strip (15) == order-ticket fallback (15).

- **Broadcast:** `US30`, `NAS100`, `USOIL` join `api.ws_live._SYMBOLS`, keyed
  as-is — no pair structure to fabricate.
- **Store:** the three frontend normalisers collapse into one rule in
  `toSlashSymbol`: six *letters* split 3/3; anything else passes through
  unchanged. `normaliseSymbol` and `toSlashPair` delegate to it.
- **Strip:** `tradeableSymbolsFromCatalogue` derives the whole catalogue —
  six-letter tickers become pairs, the rest keep their names, catalogue order.
- **Catalogue:** `US500` and `UKOIL` are removed. Nothing priced them; a
  catalogue entry is a claim that the platform trades it, not that the
  instrument exists in the world.
- **Gate:** grows to the 15.

## Consequences

- The letter rule lives in exactly one function; a fourth normaliser cannot
  grow a second opinion.
- Re-adding `US500` or `UKOIL` is now a four-link act: feed config, broadcast
  (automatic via the equality test), gate, catalogue — each link fails a named
  test until all agree.
- Broker-side tradability of CFD indices is a venue question this decision
  does not settle: the paper broker fills them; a live venue may not offer
  them. The platform's lists agree; the venue's catalogue is its own.

## Evidence

```bash
python -c "
from api.ws_live import _SYMBOLS as b
from api.auth import parse_allowed_symbols, DEFAULT_ALLOWED_SYMBOLS as d
from api.trading import _SYMBOL_CATALOGUE as c
print(len(b), len(parse_allowed_symbols(d)), len(c))"
# 15 15 15
.venv/bin/python -m pytest tests/unit/test_every_page_symbol_is_broadcastable.py \
    tests/unit/test_instrument_allowlist_agrees.py \
    tests/unit/test_instrument_specs_match_the_frontend.py -q
cd frontend && npx vitest run src/test/the_trade_strip_is_the_catalogue.test.tsx \
    src/test/symbol_normalisation.test.ts src/test/instrument_specs_from_server.test.tsx
```
