# 0047. The order ticket's offline dropdown is the verified strip fallback, not a third list

- Status: accepted
- Date: 2026-11-06

## Context

ADR 0044 derived the trade strip from the catalogue and left one verified
fallback behind it (`FALLBACK_TRADEABLE_SYMBOLS`, pinned to the catalogue by
`test_instrument_specs_match_the_frontend.py`; pinned to the broadcast set and
the order gate by ADR 0046). The sweep for that work noted
`OrderEntryForm.tsx:181` as deliberately untouched — and it was the last hand
list of its kind: a five-symbol offline dropdown, shown whenever no tick had
arrived yet, with nothing verifying it against anything. It agreed with the
gate's old 8 only by omitting four instruments the deployment prices.

## Options considered

- **Keep the five and pin it with a test.** Costs: a second verified fallback
  answering the same question as the first ("what can I trade?"), guaranteed
  to disagree with it the next time either moves.
- **Offer nothing offline — render the dropdown empty until the first tick.**
  Costs: an empty order ticket on a cold start reads as "nothing is tradeable"
  (S10-01, empty-vs-unknown), on the one surface whose whole job is taking
  orders.
- **Reuse the strip's verified fallback.** Costs: the dropdown offers two more
  pairs offline than it used to — which is not a cost at all, because ADR 0046
  pinned that list to the gate: every symbol in it can be ordered.

## Decision

`OrderEntryForm` imports `FALLBACK_TRADEABLE_SYMBOLS` from
`useInstrumentSpecs.ts` and owns no list. The offline dropdown and the strip
are the same list, verified once, in catalogue order. A raw-source test pins
that the form carries no `FALLBACK_SYMBOLS` literal of its own.

## Consequences

- The instrument list has one offline default and one verification path; a
  change to the catalogue/broadcast/gate chain updates the ticket's offline
  dropdown with no further edit.
- The five-symbol dropdown disappears. Anyone who relied on it being shorter
  than the strip was relying on an accident of a list nobody verified.

## Evidence

```bash
cd frontend && npx vitest run src/test/the_trade_strip_is_the_catalogue.test.tsx
grep -n "FALLBACK" frontend/src/components/panels/OrderEntryForm.tsx   # import only
```
