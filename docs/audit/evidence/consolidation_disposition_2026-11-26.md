# Consolidation disposition — landing onto the tip (2026-11-26)

The consolidation line (`f964571d3..83fc5c184`, 25 commits, never pushed) was built on
`claude/brave-hamilton-f9ih9s` at `2381710ec`. By 2026-11-26 that branch had moved to
`a3708c9fe` (479 commits later), which already contained `arena/baccd4c0` (merge base
`d79605183`) and `integration/controlled-full-consolidation-2026-11-15` (`df78e49c9` is an
ancestor). Re-merging the old line would have re-applied work the tip had redone. Instead, the
commits that are still needed were ported onto the current tip, and the old line is joined to the
history with `git merge -s ours`, which records it without changing a single file. That merge
commit carries this same table.

**Evidence rule.** A row says *superseded* or *present* only with a tip commit or a passing run of
the test files the old commit touched, measured on the landing branch on 2026-11-26.

| Old commit | Subject (short) | Disposition | Evidence |
|---|---|---|---|
| `f964571d3` | Merge arena/baccd4c0 (d79605183) | Present on the tip | `d79605183` is an ancestor of `a3708c9fe` (it is the merge base) |
| `bf2d3fe1e` | Merge integration/controlled-full-consolidation (df78e49c9) | Present on the tip | `df78e49c9` is an ancestor of `a3708c9fe` |
| `4e463a08a` | Register nine unregistered documents | Superseded | `scripts/docs_registry.py --check` clean on the landing branch |
| `fc77ce539` | Clear gate-evidence, A8, freshness failures | Superseded | `gate_evidence`, `correction_register --check` (A8 included) and `docs_freshness --check` pass on the landing branch; see the landing report |
| `8289049af` | Frontend colour/emoji/page-shell ratchets back to baseline | Superseded | the three ratchets pass on the landing branch |
| `68027b676` | Advanced feature log returns are a Series again | Present on the tip | `ml/features/advanced_features.py` has no ndarray `.rolling` site; `tests/unit/test_ml_advanced_feature_engineer.py` 44 passed (tip commit `de6d22411` last touched it) |
| `cb40ede15` | Regime volatility computable again | Code present; test carried over | code: no `np.nan_to_num(np.log(...))` left in `research/pipeline/mtf_fusion.py`; the new test file was absent from the tip and is carried in `f1ec45228` |
| `90d842e1d` | Tick-bar collector attaches to the orchestrator | Superseded by `4a287e143` | same defect, fixed on the tip; `test_tick_bar_collector_attaches_to_the_orchestrator.py`, `..._attach_edges.py`, `test_minute_candles_exist_and_move.py` pass |
| `8e6f9ec54` | Style: ruff-format three money modules | Dropped | style only, written against an older tree; the debt is re-measured and owned by `LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE` (by module, after the merge) |
| `f73b5448a` | MCC: assert the F279 refusal | Superseded by `fdec33c1e` | `tests/integration/test_mcc_signal_pipeline.py` 16 passed |
| `59e8c0b4c` | Register two owner-directed OPEN items | Ported in part as `c3c630eeb` | ENHANCED-PREDICTOR entry and evidence file ported; MCC entry not added — the tip decided it (`fdec33c1e`, `25043073e`; see MASTER_OUTSTANDING) |
| `800ad9555` | 12 stale ledger tests onto the chart of accounts | Ported in part as `f1ec45228` | `test_stage_completion.py` still failed on the tip and passes with this version (47); the other two files were done by `bd6fb44ac` (52 + 13 passed) |
| `eb8c5d4a8` | Style: ruff-format four broker/gate modules | Dropped | as `8e6f9ec54` |
| `d1cc143c3` | Unreachable broker raises, not an empty book | Superseded | its three test files pass (22 + 130 + 230; tip `2a63f8071`, `d7ad93d6f`) |
| `0b4c2e120` | Price the no-token order | Superseded | `tests/unit/test_executor_risk_wiring.py` 9 passed (tip `5b0567b7e`) |
| `6e674171d` | A confirmed fill is never dropped by its accounting write | Cherry-picked as `9d9e133a2` | 1 of its 3 new tests failed on the tip and passes after; the other 2 already passed on the tip |
| `47e29fba6` | Register the unfinished half of the priceless-fill policy OPEN | Folded into `8a4e7b284` | the finding lands already measured FIXED |
| `a4f5a6161` | Change-records test cannot write the real index | Superseded | the tip isolates it with `scripts.git_env.scrubbed_env`; `test_change_records.py` 42 passed (tip `ad24eef01`) |
| `2fd9a11a2` | Change-records test isolates the commit identity | Superseded | as `a4f5a6161` |
| `70241fc97` | Priceless confirmed fill tracked unknown, alerted, blocks its symbol | Cherry-picked as `8a4e7b284` | `test_priceless_fill_policy.py` 14 failed on the tip, 14 pass after; adds a close-path fix the tip needed |
| `4facb7d3e` | Gate D: label passing ledger fixtures | Superseded | its four test files pass (22 + 72 + 14 + 34; tip `ba65fd142`, `c75427fee`) |
| `29b6c273c` | OD-07: reason about the artifact kept | Superseded by `c75427fee` | its three test files pass (12 + 6 + 10) |
| `4ea6873a5` | Default XAUUSD series is the frozen file | Superseded | `tests/unit/test_cached_series.py` 19 passed (tip `f7a7ef1c0`) |
| `6fc6c2043` | Retrain route backed by a real runner | Superseded | `tests/unit/test_superadmin.py` 164 passed (tip `6c897d31e`) |
| `83fc5c184` | Orchestrator: an action that does not exist | Superseded | `tests/unit/test_orchestration_does_not_starve_or_reorder.py` 36 passed (tip `bae0b57f1`) |

## Landing commits

| Commit | What |
|---|---|
| `9d9e133a2` | port of `6e674171d` |
| `c3c630eeb` | port of `59e8c0b4c` (ENHANCED-PREDICTOR only) |
| `8a4e7b284` | port of `70241fc97` + `47e29fba6`, with the close-path fix |
| `4fedcf92f` | `docs/API_ENDPOINTS.md` regenerated (2 supervisor-review rows, 2 replay summaries; no Auth cell changed) |
| `a718f4a6b` | OPEN register entries re-measured on the tip |
| `f1ec45228` | test-only carry-over from `800ad9555` and `cb40ede15` |

## Found while landing, not fixed here

- `tests/unit/test_mcc_orders_carry_a_stop_loss.py::TestThePaperBrokerStoresTheStop` (BUY, SELL)
  fails on the untouched tip as well: the order reaches "submitted" with >= 1 unit and the stop, then
  `order.brackets_requested is True` reads False.
- The two unit failures named in the brief, now register entries
  `MULTIPLE-TESTING-TEST-KEYERROR-MODELS` and `PAPER-CLOSE-TEST-ORDER-MISMATCH`.
