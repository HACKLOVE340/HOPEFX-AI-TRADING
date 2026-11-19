# Running the prospective forward-paper campaign

*The one piece of release evidence no code can produce. Everything else in this
repository can be measured in a sandbox; this requires a machine, a live gold
price feed, and 30 days of wall-clock time.*

## What this campaign is for

The external review's requirement, verbatim: *"run the strategy forward in time
and record what actually happens."* Historical replay is explicitly **not**
accepted as a substitute, because replay lets you choose the window, re-run the
same window, and discard a run you dislike. A forward campaign records one
outcome for one period and cannot be re-run.

- **Bar:** `REQUIRED_TRADES = 600`, `REQUIRED_DAYS = 30`.
- **Current state:** `0/600 trades over 0.000 days`. Nothing has been observed.
- **Mechanism status (2026-11-18):** READY. F260 fixed the feed read (it called a
  method that did not exist and reported the AttributeError as a missing
  subscription), F261 fixed the missing trade path (it recorded bars and never
  opened a position, pinning `trades_recorded` at 0), and F262 fixed durability
  (state was saved once, at the end, and non-atomically).
- Register entry: `F240`, deliberately left **OPEN**.

## What the script refuses to do

`scripts/run_forward_paper_campaign.py` is built so it cannot manufacture
evidence. It refuses:

- a bar that is not newer than the last one it saw ("twice");
- a bar dated in the future ("future");
- a bar predating the campaign start ("predates");
- and it will **not** fall back to the frozen CSV when no live feed answers.

Its day count comes from the wall clock, not from the number of bars, so 5,000
bars collected in two days still reports **2 days**. There is no flag to
accelerate it.

## Prerequisites

**1. A live gold price feed.** The platform's `GoldFeedManager` uses whichever of
these five API keys is set. Any one is enough; several free tiers exist.

| Environment variable | Provider |
|---|---|
| `GOLDAPI_IO_KEY` | goldapi.io |
| `METALS_DEV_KEY` | metals.dev |
| `METALPRICEAPI_KEY` | metalpriceapi.com |
| `METALS_API_KEY` | metals-api.com |
| `COMMODITY_PRICE_API_KEY` | commoditypriceapi.com |

**2. Network egress to that provider.** The sandbox this work was done in could
reach only GitHub and PyPI, so no feed answered and the campaign honestly
recorded zero.

**3. Python with the repository's dependencies installed.**

## Read this before you start: the campaign never exits on its own

An earlier version of this runbook started the campaign with
`--interval-seconds 900` and no other flag. That ran **one iteration and exited**,
because `--max-iterations` defaults to 1. Anyone following it would have collected
one bar, had the process end, and concluded the campaign was running.

The release campaign is now `--forever`. It polls for a newly closed daily bar,
saves state after every tick, and runs until you stop it.

## The command

From the repository root, on a machine with a feed key exported:

```bash
export GOLDAPI_IO_KEY='<your key>'      # or any one of the five above

# 1. Prove the feed answers BEFORE starting.
#    A timestamp and a price = good. "FEED ERROR" = a key is set and failing.
#    "no live feed answered" = no key is set at all. They need different fixes,
#    and the script distinguishes them.
python3 scripts/run_forward_paper_campaign.py --once --dry-run

# 2. Start the campaign, continuously. State goes to instance/forward_paper_state.json
#    and is written atomically after EVERY tick, so a crash costs at most one tick.
python3 scripts/run_forward_paper_campaign.py --symbol XAUUSD --forever --interval-seconds 900

# 3. Read progress at any time, without disturbing the campaign.
python3 scripts/run_forward_paper_campaign.py --once --dry-run
```

`Ctrl-C` (SIGINT) or `SIGTERM` stops it within about two seconds, and it saves
before exiting.

## Running it as a service

A ready-made unit is in the repository: `deployment/hopefx-forward-paper.service`.
It runs `--forever`, sets `Restart=always`, and `KillSignal=SIGTERM` with a 30s
stop timeout. Copy it, set the paths, and enable it:

```bash
sudo cp deployment/hopefx-forward-paper.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now hopefx-forward-paper
sudo systemctl status hopefx-forward-paper
journalctl -u hopefx-forward-paper -f
```

Do **not** use `nohup` for this. A campaign measured in years will outlive the
terminal, the SSH session, and probably the host; a supervisor that restarts it
and a state file that survives the restart are the difference between a campaign
and a lost afternoon. `nohup` does not survive a reboot.

## How long this actually takes, and why the earlier estimate was wrong

One position at a time, held for a 5-bar horizon, means a daily campaign produces
at most **one closed trade per 5 bars** — about 6 a month. So:

| target | time at one symbol |
|---|---|
| 30 days of wall clock | 30 days |
| 600 trades | **roughly 8 years** |

An earlier version of this document said 1.5–2 years. That was wrong: it assumed
one trade per day, which the 5-bar holding period makes impossible. The corrected
figure is recorded because the difference decides whether the plan is realistic.

The 30-day condition is met long before the trade count. What the campaign does
in its first month is establish that the mechanism works end to end on real data;
what it proves about the model's edge arrives much later.

## What "done" looks like

Both conditions, and only both:

- **≥ 600 trades** recorded, and
- **≥ 30 days** of wall-clock elapsed since the campaign started.

Until then the verdict line reads *"This campaign has not produced release
evidence"*, which is correct and must not be paraphrased into anything stronger.

## What it does NOT establish even when it completes

Completing this campaign satisfies the *evidence bar*. It does not by itself
promote a model or authorise live trading:

- **Gate D still fails**, correctly, on `trade_evidence.json` declaring
  `reconstructed_from_oos_probabilities` rather than realized trades. Forward
  paper produces realized paper trades, which is what Gate D wants — so this
  campaign is also the route to fixing that, but only once it has actually run.
- **The ML arm loses to a rule baseline** by 0.53 pp on validated bars even after
  the calibration fix (`docs/ML_SERVING_VERDICT.md`). Forward paper measures
  whatever strategy is configured; it does not make that strategy good.
- **Live trading remains NO-GO** until every owner gate is explicitly satisfied.

## If it records zero for a long time

Check, in this order:

1. `--once --dry-run` — does the feed answer at all? If not, it is the key or the
   network, not the campaign.
2. The log — is the bar being refused as "twice" (the feed is returning a stale
   bar) or "future" (clock skew)?
3. `instance/forward_paper_state.json` — `bars_observed` and `started_at`.

A campaign that reports 0 days after a week of running is a broken feed, and the
script will say so rather than inventing progress.
