# Release qualification from a clean clone

**What this document is.** A record of what was actually executed against a
fresh clone of `arena/baccd4c0-hopefx-ai-trading`, rather than against the
working tree it was developed in. A working tree accumulates state — generated
artifacts, a local database, an installed dependency nobody declared — and a
suite that passes there can still be unrunnable for anyone else. The external
review asked for release qualification on a real runner; that runner does not
exist (F95, `CI-GATES-NEVER-RAN`), so this is the closest honest substitute, and
it is labelled as such.

**What this document is not.** It is not a CI result. It ran on the same machine
and the same interpreter that produced the code. It cannot detect a missing
dependency that happens to be installed here, and it says nothing about a
deployment, a broker, a database server or a browser.

Executed 2026-11-18 against commit `75e09a0`.

---

## The method

```sh
git clone --depth 1 --branch arena/baccd4c0-hopefx-ai-trading \
    file:///home/user/HOPEFX-AI-TRADING /tmp/fresh
```

A clone from the local repository, not from GitHub: egress to
`raw.githubusercontent.com` is blocked in this environment (see the register).
The commit fetched is the pushed tip, so the bytes are the ones a third party
would receive.

## Result 1 — every artifact the registry names is present AND correct

Nine versions. All nine artifacts exist in the clone and every declared `sha256`
matches the committed bytes.

This check found a real defect (F238): `stacking_ensemble_v1` declared
`dc33b5a14a32…` while the committed file hashes `4e57e5b9e416…`. Because
`ModelRegistry.promote()` refuses with *"model artifact checksum has changed"*
when the file does not match, that version could never be promoted again — and
nothing noticed, because the refusal reads as a tamper warning rather than as a
bookkeeping error. Fixed by re-recording the digest from the committed bytes,
with the version left `staging` and `evidence: none`.

**A correction to my own verification, recorded because it nearly produced a
false finding.** The first run of this check reported three artifacts missing.
It resolved `Path(entry["file"]).name` against the models directory, which
flattened `GCF/random_forest_model.pkl` to `random_forest_model.pkl`. The files
were tracked and present. A verification script that is wrong is worse than no
verification, because it manufactures findings.

## Result 2 — the paper evidence is reproducible from the clone

The external review's claim E was that `xgb_horizon5_fs2.pkl` was absent from the
committed tree, so a fresh checkout could not reproduce the campaign the evidence
is bound to. Measured in the clone:

| | |
|---|---|
| `paper_evidence.json` `model_sha256` | `cb49df1d13aec621…` |
| committed `xgb_horizon5_fs2.pkl` sha256 | `cb49df1d13aec621…` |
| match | **yes** |
| resolvable by registry NAME | **yes** (`xgb_horizon5_fs2` is in `versions`) |

The artifact was gitignored; it is now allowlisted after verifying that its
digest equals the ledger's recorded digest exactly, which is the condition under
which committing bytes is meaningful rather than decorative.

## Result 3 — the suites that matter run in the clone

| suite | tests | result |
|---|---|---|
| `test_committed_registry_matches_committed_bytes.py` | 3 | pass |
| `test_paper_evidence_is_honest.py` | 8 | pass |
| `test_feed_quorum_defaults_to_safety.py` | 6 | pass |
| `test_hedge_route_requires_confirmation.py` | 18 | pass |
| `test_two_equal_partial_closes_both_post.py` | 3 | pass |
| `test_account_identity_is_canonical.py` | 5 | pass |
| `test_recovery_of_unresolved_fills.py` | 6 | pass |

**49 tests, all green, from a clean clone.** The two DB-backed suites run the
full `alembic upgrade head` against a temporary SQLite file inside the clone, so
they also prove the migration chain applies to a fresh database.

## Result 4 — the gate sweep reproduces

```text
gate sweep: 16/18 runnable gates passed (2 need arguments)
  FAILED gate_d_model_accuracy
  FAILED gate_m_ml_edge
```

Identical to the working tree: the same two gates fail for the same measured
reasons, and neither is silenced.

- **Gate D** fails on the shipped model's Sharpe (0.6822 against a 1.0 bar over
  752 trades). That is the gate doing its job on a model that has not
  demonstrated edge.
- **Gate M** fails on a negative lift: the pipeline scores `ml_beats_baseline:
  False` at −1.2 pp against the rule baseline.

## What remains unreachable, stated plainly

- **No CI runner.** GitHub Actions has never assigned a job (F95). Everything
  above is a local execution. Reporting it as a CI pass would make the status
  look better without making it true.
- **No production observation.** No broker, venue, Redis worker, staging
  deployment or browser acceptance run was exercised. A capability with a
  passing test and no production observation is integrated in code and unproven
  in operation.
- **The evidence bar.** 82 realised paper trades against a 600-trade bar whose
  own arithmetic requires ~5,100 bars, 7.9× more than the model's out-of-sample
  window contains. `EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA` stays OWNER and
  OPEN.
- **The forward-paper requirement.** Historical replay is not prospective
  forward paper trading. No amount of re-running this campaign converts one into
  the other.

---

## The forward-paper campaign, started and at zero

`scripts/run_forward_paper_campaign.py` is the prospective campaign the release
checklist actually asks for. Running it once at `2026-11-18T11:56Z`:

```text
no live feed answered for XAUUSD: nothing observed.
VERDICT: 0/600 trades over 0.000 days. This campaign has not produced release evidence.
```

**That is the correct result and it is the whole point.** The script cannot
manufacture evidence:

- it refuses a bar that is not newer than the last one it saw (no double count);
- it refuses a bar dated in the future (a bar that has not closed is not an
  observation);
- it refuses a bar predating the campaign start (that is history, not a forward
  observation);
- with no live feed it records **nothing** rather than borrowing the frozen CSV,
  because a forward campaign fed from a historical file is a replay;
- its day count comes from wall-clock time, not from bar count, so 5,000 bars in
  two days still reports two days.

Seven tests pin all of that, mutation-verified three ways: removing the time
refusals fails three of them, and deriving days from bar count fails another.

The campaign is at **0 trades, 0.000 days**. It needs 600 trades and 30 days of
real elapsed time. Nothing in this repository can accelerate that, and any run
that appeared to would be wrong.

**Live trading remains NO-GO.**
