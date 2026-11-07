# 0039. The council answers one question at a time

- Status: accepted
- Date: 2026-11-05

## Context

The AI Core council panel showed nine department readings: three concerns, five
clears, one reading that could not be taken, confidence 0.67 — and eighteen
disagreement lines. Every line paired a concern with a clear, so
"the model layer is offline" was printed six times in different combinations
with readings about drawdown, feed freshness, host capacity, secret scans,
failure counters and memory. No two of those readings answered the same
question. There was no contradiction on the panel at all.

That is not cosmetic. A section that is always full is a section nobody reads,
and the one contradiction worth seeing — two departments measuring the same
quantity and reaching opposite conclusions — would arrive in the same wall of
text. The panel's other two warnings had the same shape: all 1,474
`.secrets.baseline` entries reported as "candidate secret matches, not
confirmed" on every load, and a CPU figure taken from a single 100 ms sample
compared against a 90% ceiling. None of the three could be resolved by any
action an operator could take.

## Options considered

- **Print every concern × clear pair and let the operator filter.** Costs: the
  panel is the filter. Fifteen lines that repeat one unrelated fact train an
  operator to skip the section, which is where a real contradiction would have
  to appear.
- **Pair only readings whose departments are "related".** Costs: it invents a
  graph of which departments are comparable, and it is wrong the moment two
  departments that never talked to each other measure the same thing.
- **Pair only readings that name the same question, and name the question on
  every reading.** Costs: each reading has to declare what it is about
  (`ai/council/session.py::TOPIC_BY_ACTION`), a new action with no topic is
  silent until somebody adds one (a test refuses that), and the live panel now
  shows zero disagreements — correct, and easy to mistake for the section
  being broken, so the panel states why it is empty.
- **Keep the flat secrets count and simply lower its severity.** Costs: a count
  that can never fall to zero and never rises to an incident is not a status,
  it is furniture. The baseline already records the triage; not reading it was
  the defect.
- **Sample CPU for a full minute so the number is "real".** Costs: the council
  reads on a page load, and a minute of blocking to decide whether to warn is a
  minute of the panel not loading. The window is what was missing, not the
  precision.

## Decision

A finding may name the question it answers (`ai/agent/synthesis.py::Finding.topic`),
and `synthesise` pairs a concern with a clear only when the two name the same
question. Three shapes are kept distinct rather than merged: both named and
equal → paired; both unnamed → paired, because the caller has asserted one
subject for the whole call; one named, one not → not paired, because nothing
shows they are comparable. The printed list is capped at six pairs and says how
many it left out.

Every council reading names its question through `TOPIC_BY_ACTION`, so the
council never relies on the unnamed-caller fallback. The panel states
"Concerns raised, but no department contradicted another on the same question"
when a concern exists and the list is empty.

`scan_secrets` reads the triage that is already in `.secrets.baseline`:
`is_secret: true` is a confirmed credential (critical, rotate it), an accepted
entry whose line no longer exists is drift (warning, the audit has stopped
covering the files that moved), and an entry whose line holds a `sha256`/`sha1`/
`md5`/`digest` key is a content digest, counted rather than triaged. A scanner
that reports no triage state at all is still surfaced as unreviewed — an absent
field is not a clean bill.

`cpu()` takes three 0.2 s samples, reports the median as the value, and carries
the window, the peak, the per-sample list and the core count in
`Reading.context`. The council compares the sustained figure to the ceiling and
names a peak that did not persist without turning it into a concern.

The same reading discipline was applied to the regime: `score_regime()` with no
symbol surveys the whole approved universe (`ml/approved_exports.py`, observation
only) instead of one instrument, and `core.regime_router` now reports **why** it
had no regime — `detection.ran: false` is not-measured, not a concern.

## Consequences

Easy: the section can be trusted to be about contradictions, so an empty one is
information. The three warnings that could never be resolved are now a clear
statement of what was measured — 1,474 matches, 0 confirmed, 1,346 digests, 0
stale — and any change in those four numbers is a signal. A CPU spike is visible
without being alarming, and a sustained overload still raises a warning.

Hard: a new council action with no `TOPIC_BY_ACTION` entry is never paired
against anything until somebody names its question; the test catches the
omission, but the omission is silent at runtime until then. `Reading.context` is
new in the serialised payload, so any consumer that compares whole dicts will
see an extra key. And the disagreement count on the live panel is now zero, which
an operator who has learned that "zero disagreements = healthy" must unlearn:
zero here means no two readings were about the same thing.

## Evidence

```bash
python -c "from ai.departments import build_tool_bus; from ai.council.session import build_council; \
import json; b = build_council(build_tool_bus(live_mode=False)); \
print(b['counts'], b['synthesis']['confidence'], len(b['synthesis']['disagreements']))"
# before: {'concern': 3, 'clear': 5, 'unknown': 1} 0.556 15
# after:  {'concern': 3, 'clear': 5, 'unknown': 1} 0.556  0

python -c "from ai.departments.platform_engineering import scan_secrets; print(scan_secrets())" | head -12
# finding_count 1474, confirmed 0, baseline_accepted 1474, digest_matches 1346, stale_entries 0
```

Tests: `tests/unit/test_a_disagreement_needs_one_question.py` (10),
`tests/unit/test_secret_scan_reads_the_triage.py` (15),
`tests/unit/test_cpu_reading_carries_its_window.py` (10),
`tests/unit/test_council_regime_covers_the_universe.py` (13).
