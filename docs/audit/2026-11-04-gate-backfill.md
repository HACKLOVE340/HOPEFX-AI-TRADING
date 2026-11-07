# Gate backfill — six controls that shipped without a row

**2026-11-04.** `AGENTS.md` §"Add a gate, guard, or any other safety control"
requires a `docs/GATE_EVIDENCE.toml` row for every new control, and says the row
has to be written by hand for runtime guards because `scripts/gate_evidence.py
--generate` cannot discover them. Six controls landed on this branch without
one. This note records the rows, and the mutation that proves each row's cited
tests can fail.

## Why a passing check was not enough

The ledger's checker resolves citations; it does not run them. `gate_evidence.py`
says so in its own docstring: *"This check verifies the cited test exists. It
does not run it."* The repository has already paid for that distinction — three
of the seven dead controls it found had tests, and those tests passed against
the broken code.

So each row below was proved by mutation: the guard was broken in the way the
row describes, the cited test file was run, and it had to go red. One of the six
did not, and that is the reason this note exists rather than a commit that
merely added six blocks of TOML.

## The six rows

| Row | Guard | Mutation that must break it | Result |
|---|---|---|---|
| `engine_pause_gate_fails_closed` | `api/trading.py::_check_trading_paused`, `api/superadmin/platform.py` pause/resume | read the flag with `ConfigStore.get()`, so an outage reads as "not paused" | red (1 failed) |
| `admin_job_start_requires_an_audit_row` | `api/admin_jobs.py::_audit_start` | ignore the audit result and spawn anyway | red (1 failed) |
| `generated_code_compiles_only_in_the_sandbox_process` | `strategies/dynamic_registry.py::_sandbox_marker_is_genuine` | accept the environment marker without checking `argv[0]` | red (1 failed) |
| `agent_never_loads_model_authored_code_in_process` | `brain/llm_agent.py::_static_check_strategy` | make the static screen accept everything | **green on the first run** — see below |
| `calibration_history_is_durable_and_bounded` | `ai/core/calibration.py::_prune` | make pruning a no-op | red (1 failed, 3 passed) |
| `eval_report_is_bound_to_its_candidate` | `ai/evals/gate.py::PromotionGate.check` | drop the `candidate_mismatch` branch | red (1 failed, 4 passed) |

## The one that was unproven, and what it was hiding

`_static_check_strategy` is not redundant. `_compile_strategy` answers
`_EXEC_DISABLED` **before** it screens the AST, so on the default path
(`LLM_CODE_EXECUTION_ENABLED` unset) the only screen between model output and
the person who receives a strategy is `_static_check_strategy`. That is the path
a user actually gets.

Every test in `test_llm_agent_uses_the_shared_sandbox.py` exercised the *other*
path — `_compile_strategy`, which screens the AST itself — so the screen that
runs by default had no test of its own. Mutation made it accept anything and the
whole file stayed green. This is the dead-control shape the repository keeps
finding: a control that exists, is documented accurately, and is never proved to
refuse anything.

Two tests now fail against that mutation:

- `test_the_static_check_refuses_what_the_sandbox_would_have_refused` — a banned
  import, a class without `BaseStrategy`, and a class missing `analyze`, each
  refused with the message the model would be sent; a complete strategy passes
  as the positive control.
- `test_the_agent_with_the_gate_shut_returns_no_strategy_for_unsafe_code` — the
  call site, not just the function: `generate_strategy` with the gate shut and a
  stubbed model returning `import subprocess` must return no strategy and
  `success=False`.

## Reproducing it

```bash
python scripts/gate_mutation_probe.py --list   # the six mutations
python scripts/gate_mutation_probe.py          # mutate, run, restore
python scripts/gate_evidence.py --check        # 41 gates · 41 proven
```

The probe refuses to run against a dirty tree, restores each file in a `finally`
block, and is deliberately not part of the suite: it edits tracked source in
place, and the full suite already runs the cited tests on every push.
