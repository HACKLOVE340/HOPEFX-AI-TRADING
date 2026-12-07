# AML screening facts (DRAFT, not legal advice)

What AML code exists, what it checks, and what it does not. Whether any AML duty applies to HOPEFX depends on the
activity (directive 28: software vendor, as a planning assumption) and the market (unscoped).

## Withdrawal gate (`compliance/aml.py`, 306 lines)

Rules, all configurable by environment variable (defaults in the module):

| Rule | Default | Variable |
|---|---|---|
| Single withdrawal cap | 10,000 | `AML_SINGLE_WITHDRAWAL_CAP` |
| Daily withdrawal limit per user | 50,000 | `AML_DAILY_WITHDRAWAL_LIMIT` |
| Withdrawals per 24 h | 5 | `AML_MAX_WITHDRAWALS_PER_DAY` |
| KYC approval required above | 1,000 | `AML_KYC_THRESHOLD` |
| Rapid turnaround flag (withdrawal within N h of a same-amount deposit) | 1 h | `AML_RAPID_TURNAROUND_HOURS` |

* `get_aml_gate()` without a database session factory blocks every withdrawal above the KYC threshold (fail
  closed; module docstring at the function).
* The gate is consulted twice on the withdrawal path, by design (CLAUDE.md, ADR 0021 notes).
* Withdrawals do not debit the ledger unless `WITHDRAWAL_DEBITS_LEDGER` is set; default false (CLAUDE.md).
* Alerts are stored in `aml_alerts` (`database/models.py:2382`).

## Sanctions screening (`compliance/kyc_provider.py`)

* `RefinitivScreener` calls the Refinitiv World-Check One API (docstring at line ~467 names HM Treasury and
  "450+ other lists").
* Without `REFINITIV_API_KEY` it skips screening and returns `screened=False, provider="refinitiv_unavailable"`;
  without `aiohttp` it returns `provider="refinitiv_no_aiohttp"`. Whether the KYC flow refuses on `screened=False`
  is UNVERIFIED by this draft (the call site is `compliance/kyc_provider.py:739` and `api/kyc.py:261`).

## List snapshot age (measured)

No sanctions list is stored in the repository. `find . -iname "*sanction*" -o -iname "*ofac*"` (2026-11-27)
matched only three unrelated two-factor screens in `frontend/`, `dashboard/` and `mobile-app/`. The list age is
therefore whatever the remote provider serves at call time: **UNVERIFIED**, because no provider key is configured
here and no screening call was made.

## Not found in the repository

A written AML programme, a named compliance officer, a suspicious-activity reporting procedure, transaction
monitoring beyond the withdrawal rules above, and a record of any screening run (GAP:R-02).
