# Canonical Quote and Provider Remediation

## Scope

This change unifies the HOPEFX price paths for paper-mode testing and prevents Yahoo futures or ETF data from being labelled as spot XAUUSD.

## Quote rules

- Observed market quotes are served through `data_layer/quotes.py`.
- Each quote preserves source, source timestamp, market-live state, paper-only state, age, and staleness.
- Future, stale, wrong-instrument, and opaque legacy gold cache values are rejected.
- Paper references are separate from market observations and are explicitly labelled `paper_reference` and `paper_only`.
- Charts, dashboard tickers, trade screens, REST routes, WebSockets, the price engine, and paper-broker display paths use the canonical quote service.
- Historical OHLCV is not overwritten by a current paper reference or by a current quote whose date is incompatible with the historical series.

## Provider order

The configured fallback order is:

1. Twelve Data
2. Alpha Vantage
3. Yahoo Finance

Twelve Data and Alpha Vantage require their environment keys. Missing keys are reported as `unconfigured`, not as healthy providers. Yahoo remains a fallback for supported symbols, but its futures and ETF data cannot be relabelled as spot XAUUSD.

The application currently maps all 15 configured symbols to Twelve Data. The key names are `TWELVE_API_KEY` and `ALPHA_VANTAGE_KEY` or `ALPHA_VANTAGE_API_KEY`. Do not commit credentials.

## Model and live-trading safety

The live model remains fail-closed. The quarantined/stale model was not promoted, the isolated candidate was not copied into serving models, and no age, quarantine, drift, OOS, paper-clock, or live-feature gate was weakened. `FEATURE_LIVE_TRADING` remains disabled in the development environment.

## Verification

The remediation was verified with Python compilation, Ruff, 251 focused backend tests, frontend type-checking, frontend tests, and a production frontend build. Runtime checks confirmed API readiness, Redis, Ollama, the bounded job runner, the paper broker, the self-healer, and the canonical feed diagnostics.

## Remaining external requirements

A fresh authoritative spot-metal provider key is still required for market-live XAUUSD. The current system intentionally exposes a stale paper reference rather than fabricating a live spot quote when no valid provider is configured.
