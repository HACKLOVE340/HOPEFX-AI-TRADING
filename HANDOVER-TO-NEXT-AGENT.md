# Start here — HOPEFX AI Trading

For an agent picking this up cold. Short on purpose.

**Do not trust any number written in a document, including this one.** Every claim
below is a command. Run it.

---

## 1. Which tree you are in

Work on **`main`**. `main` is the only line of development.

```bash
git checkout main
git log -1 --oneline
```

There is **one tag**, `pre-consolidation-2026-10-30` (`76d0a1d0`). It is a
**historical marker**, hundreds of commits behind `main`, with no GitHub Release
behind it. It is a verified subset of `main`: measured, it is missing 3,101 files
and every fix since. **Do not branch from it. Do not merge it.** Its only unique
content is one frontend page (`Hub.tsx`) that was deliberately removed by an owner
decision on 2026-12-07 — that decision is final and not open for revisiting.

Do not branch from the `claude/archive-arena-*` branches either. They are snapshots
of finished sessions, already folded into `main`.

## 2. Before you believe any test result

```bash
python3 scripts/ci/env_preflight.py
```

If it exits non-zero, **your environment is incomplete and the register will
under-report**. Findings will show as UNVERIFIED not because the repository is
broken but because a wheel is missing. This has cost real hours: a sandbox without
`pandas`/`fastapi`/`xgboost` made `--check` report nine findings as UNVERIFIED
against a document calling them FIXED, and it reads as nine new bugs.

Run `env_preflight.py --install` to see the fix. It prints it; it does not install.

## 3. The work queue

```bash
python3 scripts/correction_register.py --check     # summary + agreement check
python3 scripts/correction_register.py --id <ID>   # one finding, with its probe
```

`docs/audit/CORRECTION_REGISTER.md` is **the authoritative queue** — roughly 3,000
lines, with a seven-step protocol in §2 and an owner-decision table in §4. Read §2
before your first fix. It is the single most useful page in the repository.

Never hand-edit its generated block. `--write` regenerates it. `--markdown >` would
delete five of its six sections.

## 4. The protocol, in the register's words

1. **Read the full evidence first.** The `Full evidence` line points at the document
   that explains *why*. Fixing from the summary alone is wrong about a third of the
   time.
2. **Reproduce it.** Prove by execution. *Nine of the defects in this repository read
   as correct.*
3. **Write the test named in `Write this test first`, and watch it fail red** — for
   the stated reason. Use `git stash` if you need to be sure.
4. **Smallest change that turns it green.** No adjacent refactor.
5. **Expect neighbouring tests to go red. Read them before "fixing" them.** Three
   suites here encoded a defect *as the requirement*.
6. **Run the gates** — `ruff check .`, the affected tests, `--check`.
7. **Update the docs your change made stale, in the same commit.**

### Two rules that are not negotiable

- **Never weaken a risk gate, kill switch, or staleness/drift check to make a test
  pass.** Widening a tolerance to silence a failure is the same offence. If a check
  needs a bigger epsilon, it is reporting a real defect.
- **Every fix ships with a test that fails on the pre-fix tree.** A test that has
  never failed proves nothing.

## 5. What is not yours to decide

`docs/audit/CORRECTION_REGISTER.md` §4 lists findings marked **OWNER**. Picking one
silently is engineering deciding policy. **Stop and ask.** The list includes CI
billing, where price history comes from, whether to retrain the served model, the
plaintext TOTP secret, and whether the fiat wallet is the withdrawal ledger.

Related traps:

- **The model registry is correct as it stands.** The served artifact is quarantined,
  its Sharpe gate is `False`, and its trade evidence is
  `reconstructed_from_oos_probabilities`. **Gate D is supposed to be red.** Do not
  "fix" it. Do not make a synthetic or derived figure satisfy it — Gate D's contract
  is `evidence_kind` ∈ `{realized_trades, realized_paper_trades}`, `n >= 600`,
  Sharpe ≥ 1.0, SE ≤ 0.10.
- **Never fabricate data to fill a pane.** If there are no minute bars, say so. A
  resampled candle is a fabricated price observation.

## 6. Mistakes that have already been made here

Each of these shipped or nearly shipped. Do not repeat them.

- **Source-text assertions pass over real defects.** Three times in one session a
  test asserted a *string* was present in a file and passed while the feature was
  dead. One of them: `attach()` imported `get_market_data_orchestrator`, a name that
  does not exist, inside a broad `except` — so it returned `False` silently and the
  fix never ran. The test asserted `"get_tick_bar_collector" in app.py`. True, and
  useless: the bug was one layer below. **Test behaviour, not the presence of text.**
- **A `try/except` around an import is not a safety net** when the failure it
  swallows is the entire feature. It converts a crash into an empty screen.
- **Defences in depth hide mutations.** Layered gates mean removing one check leaves
  the others green. Mutation-test each check *directly*. When a mutation survives,
  check whether it was a no-op before concluding it is a test gap.
- **Approval is not a risk limit**, and `if price > 0` silently disables a check for
  market orders. A gate once waved through 101× notional.
- **A return shape is not an outcome.** `order_placed: False` was returned after a
  real fill. Assert on `broker.orders`, not `broker.positions` — the latter restores
  from Redis and will make your assertion lie.
- **Check `ls .git/shallow` before reasoning about history.** A shallow clone made
  `main` look like unrelated history and three already-merged commits look unmerged.
  `git fetch --unshallow` fixes it.
- **A measurement that agrees with your hypothesis needs re-checking more than one
  that doesn't.** Two of the errors above were caught only because a first
  measurement was re-derived.

## 7. Verify your arrival

```bash
python3 scripts/ci/env_preflight.py        # 13/13 = can measure; else fix env first
python3 scripts/correction_register.py --check
python3 scripts/ci/gate_sweep.py           # some gates fail by design (Gate D)
gh pr list --state open
```

Expect: no open PRs; Gate D failing; a register summary that matches its own
document. If `--check` disagrees with the document, read §2 before investigating —
the gap will be in UNVERIFIED (environment) or OPEN (real).

## 8. The honest status

**Live trading is NO-GO, and the reasons are about evidence, not plumbing.** No CI
runner has ever executed a step (account billing). No real broker is connected.
The trade-evidence bar is unmet. RPO/RTO are asserted, not measured.

If a change makes the register look greener without new evidence, that change is
wrong.
