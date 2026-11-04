# 0035. The schedule inventory reports; it never schedules

- Status: accepted
- Date: 2026-11-04

## Context

BOPS row 11 asks for routines on a schedule and puts the decision with the owner,
per schedule, because turning one on starts paid model calls. The loops were each
individually careful — off unless the variable is a positive finite number, first
run one interval in, ceiling consulted — and an operator still could not answer
"what is recurring on this deployment, and which of it costs money?" without
reading eight files: two loops in `ai/`, four factories in
`core/startup_factories.py`, and three loops in `core/`. A per-schedule decision
that needs eight files is one an operator makes once, by not looking.

The temptation at that point is a scheduler — one place that owns the intervals
and starts everything. That is a much larger change than the problem, and it
would move every loop's timing away from the code that knows what a safe interval
for it is.

## Options considered

- **A central scheduler owning every loop.** Costs: it becomes the second place a
  loop can live, and every existing loop either migrates (a rewrite of eight
  background tasks and their tests) or stays and drifts from the scheduler's
  picture. The picture is what was missing, not the timing.
- **Nothing; document the eight files.** Costs: the document decays silently —
  this repository has already found four documents describing state that no
  longer held — and a table in Markdown cannot tell an operator what is on *now*.
- **A read-only inventory that asks the modules.** Costs: each row must be kept
  honest by a test, and the inventory cannot see a loop nobody registered.

## Decision

`ai/schedules.py` holds a registry of the recurring tasks and reports, never
schedules. For the two loops that spend money, the interval is **asked of the
module that runs them** (`ai/evals/schedule.py:interval_s`,
`ai/improve/cycle.py:interval_s`) rather than re-derived, so the inventory cannot
disagree with the runner. For the rest, the documented default and floor are
carried on the row, and "unset" resolves to the default rather than to "off" —
a fresh deployment with eight loops running must not read as idle.

Each row states whether the loop itself spends model calls, and separately whether
it dispatches work that does. The second column is the one that gets missed: the
trigger drain and the agent sweep look free and are not.

`GET /safe-platform/schedules` serves the same object to an admin, and the
capability row is `_VIEW` — a surface that could also start or re-time a loop
would be a second, weaker door to every spending decision at once.

## Consequences

Easy: the owner's per-schedule decision is a choice between named rows, with the
cost character on the row. Adding a loop means adding a row, and a test fails
until its entry point resolves and its spending flag is stated.

Hard: the inventory only knows what is registered. A loop added without a row is
invisible to it, and nothing in the platform forces registration — the test
asserts the rows are true, not that the list is complete. The cost estimate is
the other limit: the inventory reports which loops run and cannot turn an interval
into a bill, and it says so rather than guessing.

## Evidence

- `tests/unit/test_every_recurring_task_is_visible_and_priced.py` — 19 tests:
  every entry point resolves (including dotted `Class.method` paths), opt-in
  tasks are off when unset, always-on tasks report the interval the code applies,
  the modules' own refusals (zero, negative, `inf`, `nan`, non-numeric) are
  repeated rather than second-guessed, floors are applied, an unreadable module
  is `unreadable` rather than `off`, and the route returns the same inventory.
- `scripts/gate_mutation_probe.py` name `recurring_tasks_are_visible_and_priced`:
  replace the delegated interval with `None` and the parity tests go red.
- The full suite caught this decision's own gap: `/safe-platform/schedules`
  shipped without a capability row and
  `test_ai_control_plane_authorization.py::test_every_endpoint_is_classified`
  failed on it. Fixed at `6d0e581`; suite green at 31 212 passed, 0 failed.
