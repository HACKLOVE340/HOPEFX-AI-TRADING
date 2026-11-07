# 0046. The order gate permits what the terminal can offer, and nothing it cannot price

- Status: accepted
- Date: 2026-11-06

## Context

A fresh full-suite run aborted at collection:
`test_instrument_allowlist_agrees.py` parses `const SYMBOLS` out of
`Trading.tsx` — an array that stopped existing when the chart pickers started
reading the deployment's history coverage (ADR 0043). One stale regex was
holding the entire unit suite hostage, and the last full sweep had missed it
only because it started before the working tree settled.

Repairing the parser honestly — pointing it at what the terminal now offers —
exposed a live defect underneath, one the old parser had been looking at the
wrong page to find:

- the shipped order gate (`DEFAULT_ALLOWED_SYMBOLS`, `.env.example`) permitted
  **8** instruments, frozen since the ETHUSD incident;
- the trade strip offers **12** (catalogue-derived per ADR 0044 — and the same
  12 back when it was a hand list, so the gap predates the derivation);
- `OrderEntryForm`'s dropdown offers whatever the price channel broadcasts —
  the same 12;
- the server's own catalogue serves **17** as "tradeable instruments".

So in a default deployment the terminal offered XAG/USD, XPT/USD, NZD/USD and
USD/CAD, and the order gate 400'd all four: fetchable, quotable, selectable,
then refused at commit — the exact ETHUSD failure the gate's own comment
records, with four more names. (The chart picker's 8 coincided with the gate,
which is why the old test stayed green while looking at the wrong page.)

Two further facts measured on the way:

- the price channel broadcasts exactly the strip's 12;
- the feed config configures 15 — `USOIL`, `NAS100` and `US30` are fetched but
  deliberately never broadcast, because the client cannot map them to
  BASE/QUOTE (the six-letter rule). The old `[A-Z]{6,8}` regex in the
  broadcastable test was character-blind to all three, hiding that gap from
  the very test written to catch it.

## Options considered

- **Fix only the stale regex.** Costs: the suite unblocks, the four-symbol
  refusal ships on, and the parser keeps pointing at a frontend literal — the
  next derivation rots it again.
- **Widen the gate to the whole catalogue (17).** Costs: permitting orders in
  instruments no surface can price — `UKOIL` has no feed source at all, and
  the three unmapped indices are never broadcast. That is the gate silently
  allowing what the system cannot quote: fail-open with extra steps.
- **Anchor the gate to the broadcast set and enforce equality both ways.**
  Costs: every future instrument needs a conscious three-file change
  (catalogue, broadcast, gate) — which is the point.

## Decision

`DEFAULT_ALLOWED_SYMBOLS` grows from 8 to 12 — exactly the price channel's
broadcast set, which is what the order ticket can offer and the strip derives
from. `.env.example` matches. The gate anchors to **offerable and priceable**:
an instrument no surface can quote — `UKOIL`, and the three configured-but-
unbroadcast indices — stays refused until it can be offered, and the refusal
is a named, conscious list rather than a parser's blind spot.

Enforcement moves to the authorities instead of frontend literals:

- `test_instrument_allowlist_agrees.py` derives the offer set from
  `api.ws_live._SYMBOLS` and the strip from `api.trading._SYMBOL_CATALOGUE`,
  and asserts **gate default == `.env.example` == broadcast set**, both
  directions;
- `test_every_page_symbol_is_broadcastable.py` reads the feed config with a
  real YAML parse (no character-class regex), asserts every mapped configured
  symbol is broadcast, and pins `USOIL`/`NAS100`/`US30` in a named
  `KNOWN_UNBROADCAST` set so a new configured-but-unbroadcast symbol fails
  until someone consciously pins or broadcasts it;
- the strip-side parsing that remains (`FALLBACK_TRADEABLE_SYMBOLS` order,
  per ADR 0044) stays in `test_instrument_specs_match_the_frontend.py`.

## Consequences

- A default deployment no longer offers an order the gate will refuse.
- Adding an instrument is now a four-place act: catalogue, broadcast, gate
  default, `.env.example` — each missing place fails a named test rather than
  surfacing as a 400 in front of an operator.
- `USOIL`, `NAS100`, `US30` are one conscious decision away from being
  orderable: broadcast them, grow the gate, strike the pin. Until then they
  stay configured, unbroadcast and refused — visible, not hidden.
- Backend tests import frontend authorities through the server's own modules
  or parse configuration, never frontend source shapes; the two remaining
  frontend-source pins (the strip fallback and the specs fallback) parse
  constants that exist solely as verified offline defaults.

## Evidence

```bash
# The four lists, measured at decision time:
python -c "from api.auth import parse_allowed_symbols, DEFAULT_ALLOWED_SYMBOLS as d; print(len(parse_allowed_symbols(d)))"   # 8 -> 12
python -c "from api.trading import _SYMBOL_CATALOGUE as c; print(len(c))"                                                    # 17
python -c "from api.ws_live import _SYMBOLS as s; print(len(s))"                                                             # 12
python -c "import yaml; print(len(yaml.safe_load(open('config/multi_source_feed.yaml'))['multi_source_feed']['symbols']))"   # 15

# The enforcement:
.venv/bin/python -m pytest tests/unit/test_instrument_allowlist_agrees.py \
    tests/unit/test_every_page_symbol_is_broadcastable.py -q
```
