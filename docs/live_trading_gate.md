# Live Trading Gate — 30-Day Paper Trade Requirement

!!! warning "This is one required gate, not the only readiness check"
    A live-trading decision also depends on successful model retraining,
    reviewed model promotion, broker reconciliation, restart recovery, and
    end-to-end execution tests. The 30-day paper-trading period is required,
    but it cannot substitute for those technical and operational controls.

---

## Why this gate exists

`scripts/enable_live_trading.py` will refuse to activate live execution until:

1. Paper trading has run for **≥ 30 days** of logged evidence (measured from the
   application's own logs — see Step 4)
2. **Zero execution errors** appear in those logs
3. OANDA credentials are set and pass live validation
4. Risk limits (`RISK_MAX_POSITION_SIZE_PCT`, `RISK_MAX_DRAWDOWN_PCT`) are configured
5. You **type a confirmation phrase** — the script will not proceed silently

If none of the application's log files exists, checks 1 and 2 **fail**. A missing
log is not a clean log: this gate treats absent evidence as unproven.

This is intentional. Deploying an algorithmic trading system to a live account
without a validated paper trading period is how accounts get blown up.

---

## Step 1 — Create a free OANDA practice account

1. Go to [https://www.oanda.com/register/](https://www.oanda.com/register/)
2. Select **"Practice Account"** (free, instant, no real money)
3. From the dashboard: **Manage API Access → Generate Token**
4. Copy your **API token** and **Account ID**

---

## Step 2 — Configure credentials

```bash
# .env
OANDA_API_KEY=your_practice_api_token
OANDA_ACCOUNT_ID=001-001-XXXXXXX-001
OANDA_ENVIRONMENT=practice
```

---

## Step 3 — Validate connectivity

```bash
python scripts/validate_oanda.py
```

Expected output:

```
OANDA practice API validation
========================================
✓ API key present
✓ Account reachable: balance $100,000.00
✓ XAU_USD pricing available: bid=2048.12 ask=2048.34
✓ Test order placed and cancelled
All checks passed — ready for paper trading.
```

If any check fails, see [DEBUGGING.md](DEBUGGING.md) for OANDA-specific troubleshooting.

---

## Step 4 — Start paper trading

```bash
# Unified paper-trading entry point; keep the broker explicit.
python run.py --broker oanda --mode paper
```

On startup the application writes `logs/hopefx_all.log` (every record),
`logs/hopefx.log`, `logs/hopefx_errors.log`, and `logs/hopefx_events.jsonl`
(WARNING and above, as JSON). `enable_live_trading.py` measures the span between
the earliest and the latest line in those logs and counts `ERROR`/`CRITICAL`
entries in them. There is no separate start-timestamp file to maintain.

**Leave it running.** The measured span starts at your first logged line, so
gaps in uptime do not reset it — they lengthen the wall-clock time before the
requirement is met. The gate also prints how many distinct days carry activity,
so you can see whether "40 days" means 40 days of trading or 40 days with one
line at each end.

---

## Step 5 — Monitor during the 30 days

Check progress at any time:

```bash
python scripts/enable_live_trading.py --check-only
```

At day 12 the two log-derived checks read:

```
  ✗ Paper trading ≥ 30 days
      12 day(s) spanned by logged evidence, 12 day(s) with activity — need 18 more. No ERROR/CRITICAL entries in hopefx_all.log (1840 line(s) scanned)
  ✓ Zero execution errors in paper trading logs
      No ERROR/CRITICAL entries in hopefx_all.log (1840 line(s) scanned)
```

The script exits non-zero while any check fails, so this is safe to run in CI or
a pre-launch script.

---

## Step 6 — Request live trading review (after all gates pass)

Thirty days of clean paper trading is only one prerequisite. Before any live
activation, confirm current model-promotion evidence, broker reconciliation,
restart recovery, execution and kill-switch tests, security/CI status,
conservative risk limits, and an explicit operator review. Do not enable live
trading by only changing environment variables.

Once all checks pass:

```bash
python scripts/enable_live_trading.py
```

The script will:

1. Re-run all prerequisite checks and exit non-zero if any of them fails
2. Ask you to type: **`I understand this uses real money`**
3. Set `FEATURE_LIVE_TRADING=true` in `.env`
4. Print the next steps — it does **not** restart the application for you

!!! danger "Real money"
    After this step, the application will place real orders on your OANDA live
    account. Ensure your risk limits are set conservatively before proceeding.

---

## Risk limit recommendations before going live

| Parameter | Conservative | Moderate |
|---|---|---|
| `RISK_MAX_POSITION_SIZE_PCT` | `0.01` | `0.02` |
| `RISK_MAX_DRAWDOWN_PCT` | `0.05` | `0.10` |
| `RISK_MAX_DAILY_LOSS_PCT` | `0.02` | `0.05` |
| `MAX_OPEN_POSITIONS` | 2 | 5 |

**These are fractions, not percentages** — `0.05` is 5%, and `RISK_MAX_DRAWDOWN_PCT=5`
would ask for a 500% drawdown. `risk/drawdown_tracker.py` documents the unit as
"a fraction, not dollars" and `.env.example` ships `0.05` / `0.10` / `0.05`.

Start conservative. You can always increase limits after observing live behaviour.

---

## Frequently asked questions

**Can I skip the 30-day requirement?**

```bash
python scripts/enable_live_trading.py --force
```

`--force` bypasses the duration check only; it does not replace model,
reconciliation, recovery, security, risk, or operator gates. Use only in
development environments with a practice account — never on a live account.

**What counts as an "execution error"?**

Any `ERROR` or `CRITICAL` entry in the log the gate reads: `logs/hopefx_all.log`
when it exists, otherwise the next of `hopefx.log`, `hopefx_events.jsonl`,
`hopefx_errors.log`. Rotated generations (`hopefx_all.log.1`) count too. A line
that merely contains the word "ERROR" inside its message is not counted; a line
containing "execution failed" is, at any level. The check names the file it read
and how many lines it scanned, so a thin log is visible rather than reassuring.

**Does the 30-day clock reset if I restart the app?**

No. The span runs from the earliest line in the logs to the latest, not from
continuous uptime, so restarts are fine. The gate also reports how many distinct
days carry evidence, which is the figure to watch: a 40-day span containing two
lines is not 40 days of paper trading.

**What if I want to run paper trading indefinitely?**

Leave `FEATURE_LIVE_TRADING` unset or `false`. The application runs in paper
mode by default and will never place real orders.
