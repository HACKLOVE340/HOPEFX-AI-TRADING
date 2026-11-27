# XAUUSD intraday data: provider terms, and how any provider is admitted (2026-11-27)

Status: a dated research record (tier T3). Documentation only; no provider was enabled or disabled, no key was
used, no data was fetched. Not legal advice: whether a licence permits a given display is for the owner and counsel
to confirm (counsel question 18 in `legal-fact-drafts/counsel_questions.md`).

Owner decision T1-04 (directive 37): market data is **provider-agnostic** ("any data provided", consistent with
MO:A0). That is not a licence waiver: each provider's display and redistribution terms are read and recorded before
its data is shown.

## Twelve Data (the provider MO:A0 says the live configuration enables)

In the code: `data_feed/multi_source_feed.py` lists `twelve_data` in `_FALLBACK_ORDER` (line 104), reads its key
from `TWELVE_API_KEY` (line 175) and a per-symbol `twelve_data_symbol` (line 193). Which XAUUSD symbol the
deployment configures, and whether the deployment's key is on a paid plan, is UNVERIFIED here (the key is held in
the host `.env`, MO:A0).

Pages read on 2026-11-27 (through a scraping tool's query mode, so the wording below is the tool's extraction of
the page; it was not compared word for word with the live page and is **UNVERIFIED as verbatim**):

* **Terms of Use**, https://twelvedata.com/terms ("Last updated: January 1, 2026"):
  * the licence is "solely for Internal Use", defined as "use solely for Customer's internal business purposes and
    not for redistribution or external commercial purposes", "except as otherwise expressly permitted by your
    Subscription Tier, Data add-ons, or a separate written agreement";
  * data may be displayed "to Authorized Users ... or third parties as expressly permitted by your Subscription
    Tier, Redistribution Rights Add-On, or separate agreement";
  * redistribution or external display only "if and as expressly authorized by a Redistribution Rights Add-On or
    separate written agreement ... (including compliance with attribution requirements)";
  * Free Tier data may not be used for commercial purposes, and no commercial use is permitted during a free trial;
  * some tiers or add-ons may permit limited redistribution "subject to additional terms, attribution requirements,
    exchange rules, and separate agreements", possibly including agreements "directly with Third-Party Providers".
* **Individual pricing**, https://twelvedata.com/pricing:
  * "Internal display data access": "View-only access for internal use within your applications and dashboards.
    The data may be displayed but cannot be programmatically processed, stored, transformed, or redistributed."
  * "Internal non-display data access": "The data may not be redistributed or made available to external parties."
  * Commodities market data: "No" on Basic, "Yes" on Grow, Pro and Ultra. Real-time forex is listed under Core.

### What this means for HOPEFX (a reading for the owner, not a legal conclusion)

* Showing Twelve Data prices or bars to platform users is display to third parties, so on the individual plans as
  read it needs a **Redistribution Rights Add-On or a separate written agreement**. Showing them to **anonymous**
  visitors is the same question, wider; item 3 of the platform queue put the market-data routes behind a token,
  which narrows it but does not remove it.
* Whether XAU/USD is covered at intraday intervals on the deployment's plan (commodity or forex category) is
  **UNVERIFIED**: the pages read do not name XAU/USD, and no call was made.
* Until the add-on or agreement is recorded, Twelve Data is not admitted for display under the rule below. Internal
  non-display use (for example a retrain input, MO:A0) is a separate question the pricing page also limits.

## How any provider is admitted ("any data provided")

A provider's data is shown to users only after all of the following are recorded in this directory (a dated file per
provider), so "any data provided" never becomes "any data shown":

1. **Terms read first.** The terms of use and the plan page, with URLs and the date read, quoting the clauses on
   internal use, display to third parties, anonymous display, redistribution, attribution and any exchange or
   third-party agreement. Anything not found is written as UNVERIFIED, not assumed.
2. **Licence recorded.** Which plan or add-on the owner holds, whether it permits display to signed-in users and to
   anonymous visitors, and any attribution text the provider requires.
3. **Per-symbol, per-timeframe score.** Coverage measured against the platform's own symbols and timeframes (ADR
   0062 item 3, provider universe scored per symbol and timeframe), recorded with the date measured. A symbol or
   timeframe the provider does not cover keeps the honest 503 (CLAUDE.md: no fabricated data; no yfinance XAUUSD
   ticker).
4. **Admitted for display only when 1 to 3 are recorded and the licence permits it.** Otherwise the provider may be
   used only as the licence allows (for example internal, non-display), or not at all.

OANDA stays an executor only (ADR 0062). This rule changes no code; enforcing it in the feed configuration is
future work.
