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

## The command

From the repository root, on a machine with a feed key exported:

```bash
export GOLDAPI_IO_KEY='<your key>'      # or any one of the five above

# 1. Prove the feed answers BEFORE starting. Expected: a timestamp and a price.
#    If this prints "no live feed answered", nothing below will collect anything.
python3 scripts/run_forward_paper_campaign.py --once --dry-run

# 2. Start the campaign. It polls every 15 minutes for a newly closed daily bar.
#    State goes to instance/forward_paper_state.json.
python3 scripts/run_forward_paper_campaign.py --symbol XAUUSD --interval-seconds 900

# 3. Read progress at any time, without disturbing the campaign.
python3 scripts/run_forward_paper_campaign.py --once --dry-run
```

## Running it as a service (so a closed terminal does not end it)

```bash
mkdir -p var/log

nohup python3 scripts/run_forward_paper_campaign.py \
    --symbol XAUUSD --interval-seconds 900 \
    >> var/log/forward-paper.log 2>&1 &

echo $! > var/run/forward-paper.pid
```

A systemd unit is preferable on a long-lived host, because `nohup` does not
survive a reboot:

```ini
# /etc/systemd/system/hopefx-forward-paper.service
[Unit]
Description=HOPEFX prospective forward paper campaign
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/HOPEFX-AI-TRADING
Environment=GOLDAPI_IO_KEY=<your key>
ExecStart=/usr/bin/python3 scripts/run_forward_paper_campaign.py --symbol XAUUSD --interval-seconds 900
Restart=always
RestartSec=60
StandardOutput=append:/var/log/hopefx-forward-paper.log
StandardError=append:/var/log/hopefx-forward-paper.log

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hopefx-forward-paper
sudo systemctl status hopefx-forward-paper
```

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
