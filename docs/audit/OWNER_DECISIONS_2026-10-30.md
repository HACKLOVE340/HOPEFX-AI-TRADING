# Owner decisions — one recommendation each

Every finding below is marked **OWNER** in `docs/audit/CORRECTION_REGISTER.md`, or is blocked on something only the account holder can do. Engineering has taken each one as far as it can without the decision: the measurement is done, the options are costed, and the recommendation is the one I would ship.

Nothing here has been applied. Pick an option per row and it becomes a plan; the ones marked "no action needed" need nothing from you but a look.

Verified 2026-10-30 against commit `6a2352f` on `arena/eeb9ce1b-hopefx-ai-trading`.

---

## 1. F146 · Does feature drift block inference by default?

**Recommendation: keep `DRIFT_BLOCK=false`. Do not flip it. Make the guard able to run first.**

The measurement changed the question. Ran `python scripts/drift_guard_report.py` (first successful run in this checkout):

```
active         False   reason: not_measured
coverage       0/0 (n/a), floor 50%
buffer         0/50
-> DRIFT_BLOCK cannot act: the guard is cold, not broken — no prediction has
   been scored yet. Run predictions through it and re-read.
```

The artifact is **present and correct** — `ml/saved_models/feature_stats.json` is tracked, holds 176 features, and loads. What is missing is predictions: the guard needs a full 50-prediction window before it computes a z, so on a freshly started process it has not measured anything yet. That is its state after every restart, and it is why `DRIFT_BLOCK` cannot refuse anything today whether it is set `true` or `false`.

So flipping the default is not dangerous *right now* — but it is also not a protection right now. It would show as "in force" while the guard is idle, which is the worst of the three states: safe-looking and unevaluated.

*(This paragraph corrected an earlier draft of this document, which said the stats file was absent. It is not; the reason string said so, and the reason string was wrong. Fixed in `fd56e13` — see `CODE_READING_FINDINGS.md`.)*

What to decide, in order:

| # | decision | recommendation |
|---|---|---|
| 1a | Get the guard to actually run one cycle and read the split it reports | **Yes** — `feature_stats.json` already exists and loads; what has not happened is 50 predictions through the guard. Nothing to authorise yet: this is observation, and it is the prerequisite for 1b. |
| 1b | Once it runs: block on drift, warn, or block with the zero-filled features excluded | **Warn first, for one release, and read the split.** 12 of the 14 features over the old threshold were features nothing supplied. Blocking today converts a feed outage into a trading halt reported as `feature_drift`. |
| 1c | `DRIFT_Z_THRESHOLD` 4.0 (code) vs 3.0 (deployed chart) | **4.0** until 1b is settled. 3.0 on zero-filled features is noisier, not stricter. |
| 1d | `MODEL_QUALITY_BLOCK` | **Leave `false`** with the same reasoning; the code comment already ties it to this default. |

Added `tests/unit/test_drift_block_flag_is_wired.py` (5 tests) to prove the surfaces and the engine are talking about the same variable. It is not vacuous — renaming the variable fails it.

---

## 2. BALANCE-SOURCE-SPLIT · Which number is the customer's balance?

**Recommendation: keep `WITHDRAWAL_DEBITS_LEDGER` off. Do NOT enable it until balances are reconciled into the ledger. The code fix (below) can ship now, separately, because it changes no money.**

This was recorded as "partial"; it is actually **approval-gated**, and the gate is correct. `api/billing.py::get_balance` returns the broker account with a subscription-manager fallback while a withdrawal debits `wallet_transactions`. Turning the flag on makes the two agree — but the ledger holds no seeded balances, so every existing account would show a zero or a wrong number, and reconciliation **writes money records**.

| # | decision | recommendation |
|---|---|---|
| 2a | Enable `WITHDRAWAL_DEBITS_LEDGER` now | **No.** Reconciliation must land first, and it is an approval-gated money write. |
| 2b | Authorise a read-only reconciliation *report* (what each account's ledger balance would be, written nowhere) | **Yes** — no money records, no user-visible change, and it is the input to 2a. |
| 2c | After 2b checks out: one-time backfill | **Then yes**, as its own change with its own review. |

---

## 3. F95 · GitHub Actions runs nothing

**Recommendation: check GitHub → Billing → Actions.** Nothing in the repository can fix this.

Confirmed live, 2026-10-30:

```
run 40996239175  k6 (load): failure  runner=none  started=null  completed=null
run 40646450525  pip-compile: failure  runner_id=0  runner_name=""  steps=0
```

Jobs are created, closed in seconds, never assigned a runner, and have zero steps. That is the billing signature, not a workflow bug. While it stands, every CI gate in the repo is unverified — including the ones this work would otherwise have leaned on.

---

## 4. SEC-ROTATE · Rotate the two exposed credentials

**Recommendation: rotate both now. Assume the placeholder-looking values are real.**

Two items, both account actions outside the repository: the superadmin credential named as item 6 of the AI Core spec, and the second credential SEC-ROTATE lists. The tracked tree reads as placeholders, but "reads as a placeholder" is not evidence that the deployed value is one, and rotation is cheap.

---

## 5. MODEL-PROVENANCE-DISAGREES · Close it?

**Recommendation: close, with a one-line note.** The sidecar's `trained_at` and the sha-bound active-registry provenance now agree to within 0.0 days, and the probe refuses to call a validation-only sidecar verified. Changing a finding's status is the owner's call in this register, which is why it is still open.

Note it does **not** make the model fresh: separate freshness decision, tracked as MODEL-166-DAYS-OLD, and still blocked on H1 data.

---

## 6. A9 · The `UNIQUE(client_order_id)` duplicate-fill guard never fires

**Recommendation: make it live**, fed from `trade_executor`'s 64-bit id. Today it is documented as the duplicate-fill guard, has 2 writers, and fires for neither. A constraint everyone believes is enforced is worse than no constraint: it is the thing an operator stops checking.

If the 64-bit id turns out not to be stable across retries, the fallback is **drop the constraint and say so in the doc** rather than leave it latent.

---

## 7. AI-SCOPE · Four scope questions (a–d)

**Recommendation: answer (a) and (b) now; (c) and (d) can wait for the hardware decision.**

| | question | recommendation |
|---|---|---|
| a | The six Business Operations department names, before the Figma rebuild | **Confirm now.** Iteration is expensive under the Starter-plan rate limit, and renaming later reopens every screen. |
| b | Which surfaces route through AI Core vs. a direct provider | **Answer now.** It decides which of the two AI panels the density work should keep investing in. |
| c | Local model hosting vs. API | Defer until (d). |
| d | Hardware budget for (c) | Defer — no engineering cost accrues while it is open. |

---

## 8. MODEL-166 · Retrain freshness

**Recommendation: keep blocked, no decision needed yet.** It needs H1 OHLCV; the sandbox has daily CSVs only (ends 2026-03-25, 219 days old). Nothing to choose until the data exists.

---

## Not owner decisions (blocked on something else)

| item | what it needs | who can unblock |
|---|---|---|
| F61 / F107 | a practice order on the venue and a populated venue-evidence record based on `docs/VENUE_EVIDENCE.example.toml` | account access |
| Dev-ledger check | dev environment access | account access |
| `hdwallet` import | the dependency available in the environment | engineering, when installed |

---

## What I would do first, if you only answer one thing

**Row 2b** — a read-only reconciliation report. It costs no money records, it unblocks the balance split, and it is the only item here that is both a correctness problem and one step from shippable.
