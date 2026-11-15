# 0044. The trade strip is read from the catalogue, and its offline default is verified against it

- Status: accepted
- Date: 2026-11-06

## Context

The Trade page's symbol strip — twelve cards, digits 1–9 select by index — was
backed by a hand-copied list, commented as "mirrors the 6-char pairs in
config/multi_source_feed.yaml". At the time of writing, three lists disagreed:

- `api/trading.py::_SYMBOL_CATALOGUE` — 17 symbols, the list the order path
  actually accepts orders against, served at `GET /api/trading/symbols`;
- `config/multi_source_feed.yaml` — 15 symbols, the list the tick feed polls;
- `frontend/src/pages/Trade.tsx::SYMBOLS` — 12, with no filter in the code, only
  a prose comment ("Oil/indices use non-standard tickers and are intentionally
  excluded until their slash-mapping is handled").

All three, filtered by that stated rule — the ticker is six *letters*, so the
store's `normaliseSymbol` can split it into BASE/QUOTE — yield the same twelve.
The page's copy was correct the way a photograph of a timetable is correct: it
matched on the day it was taken. It already disagreed in shape — XPT/USD sat
third in the hand list and twelfth in the catalogue, so the moment the two lists
were compared, digits meant different instruments — and F5-01 is the precedent
for what duplication does here: the risk calculator's private copy of the pip
table had drifted 10× from the catalogue and stayed wrong until a test was
written against the *authority*.

This is the same defect class ADR 0043 closed for the chart pickers: a list the
client hand-maintains beside an authority it could have asked.

## Options considered

- **Keep the hand list.** Costs: silent drift by construction. The catalogue is
  where new instruments land; the strip is where traders look for them. Nothing
  connects the two, so every new listing needs someone to remember this file,
  and the failure mode is invisible — a market the deployment trades, the
  terminal simply doesn't offer, while the page's comment keeps asserting a rule
  it no longer provably follows.
- **Render the catalogue verbatim — drop both the filter and the fallback.**
  Costs: wrong in a worse direction. The catalogue deliberately lists US30,
  US500, NAS100, USOIL and UKOIL; slicing NAS100 to a "pair" hands the store
  `NAS/100`, and a failed fetch would empty the strip entirely — a trading
  terminal that looks closed because one GET hiccuped.
- **Derive from `GET /api/trading/symbols` with the slash rule as code, keep a
  verified fallback, and mark the degraded case.** Costs: one more hook, and the
  fallback needs its own enforcement or it becomes a second hand list — which is
  exactly what it would drift into without a test.

## Decision

The strip's universe is derived: every catalogue entry whose ticker matches
`^[a-z]{6}$` (six letters, not six characters), slash-joined, in catalogue
order — order included, because digits 1–9 select by index and the strip must
not renumber a trader's keys depending on whether a fetch succeeded. `Trade.tsx`
owns no list.

The offline default lives beside the hook in
`frontend/src/hooks/useInstrumentSpecs.ts` as `FALLBACK_TRADEABLE_SYMBOLS`,
under the same rule as `BUILTIN_SPECS` (F5-01): a fallback nobody verifies is
just a second opinion, so
`tests/unit/test_instrument_specs_match_the_frontend.py` compares it to the
catalogue's slash-mappable members, order included.

The fallback is *marked*, not swallowed (F1-01): `useTradeableSymbols` reports
`failed` when the catalogue read errored — an empty-but-successful catalogue is
a limited answer, not a broken one, and is not a failure — and when `failed`,
the page renders "Instrument catalogue unreachable — showing the built-in list;
the live set may differ" beside the cards it describes. The shared
`['trading', 'symbols']` query retries once, immediately (`retryDelay: 0`,
identical options on both hooks using the key), so a failed read becomes an
error in milliseconds rather than after the default 1 s backoff.

## Consequences

- Adding an instrument to `_SYMBOL_CATALOGUE` puts it on the terminal's trade
  strip with no client change; removing one removes the card. The comment that
  restated the rule in prose is gone — the rule is code now.
- The catalogue being the authority means a *mistake* there reaches the strip
  instantly too. That is the correct coupling: the strip must never offer what
  the order path would reject, and never omit what it would accept.
- Deep links and signal hand-offs for a symbol the strip does not list are
  passed through untouched — the order form owns validity; the strip only
  decides which card is highlighted.
- The F1 matrix's Trade row is meaningful again: Trade used to render
  byte-identically with the backend down (the row passed only because the page
  crashed before rendering in full-suite runs — see the outcome), and now the
  degraded marker separates healthy from dead.
- The verification test pins the fallback to the catalogue *including order*, so
  any catalogue reordering is a deliberate act that must touch this test.

## Evidence

```bash
# The three lists, measured at the time of the decision:
python -c "from api.trading import _SYMBOL_CATALOGUE; print(len(_SYMBOL_CATALOGUE), list(_SYMBOL_CATALOGUE))"
# 17 — incl. US30, US500, NAS100, USOIL, UKOIL, XPTUSD
python -c "import yaml; print(list(yaml.safe_load(open('config/multi_source_feed.yaml'))['multi_source_feed']['symbols']))"
# 15 — no UKOIL
grep -c "USD" frontend/src/pages/Trade.tsx   # the hand list: 12

# The enforcement, both directions:
.venv/bin/python -m pytest tests/unit/test_instrument_specs_match_the_frontend.py -q
cd frontend && npx vitest run src/test/the_trade_strip_is_the_catalogue.test.tsx
```
