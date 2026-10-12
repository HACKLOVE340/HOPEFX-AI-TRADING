# Per-page institutional depth — content-scoped capture

Source: `anatomy/superadmin.json` (97 of 97 routes captured at the time of this run), superadmin session, content area only (`<main>`). Rubric: `analyze-anatomy.py`; benchmarks: `RESEARCH-notebook.md`.

| Floor | Meaning | Pages failing |
|---|---|---|
| F1 | live data surface (table/canvas/chart in content) | 26 of 96 |
| F2 | >=2 content headings | 8 of 96 |
| F3 | >=3 in-page controls | 27 of 96 |
| F5 | explicit loading/empty/error/denied state | 62 of 96 |
| F4 | drill-down link to a detail route | **96 of 96** — no page links to a record (F-44; classified offline against `routes.tsv`) |

Scores (of the 4 floors scored in this pass; F4 is a separate pass and fails on every page): 0/4 = 1 page, 1/4 = 5 pages, 2/4 = 31 pages, 3/4 = 42 pages, 4/4 = 17 pages

## Pages, weakest first

| Route | Score (/4) | chars | tbl | canv | charts | btn | inp | links | headings | states |
|---|---|---|---|---|---|---|---|---|---|---|
| `/reset-password` | 0/4 | 127 | 0 | 0 | 0 | 0 | 0 | 2 | Invalid reset link | — |
| `/forgot-password` | 1/4 | 141 | 0 | 0 | 0 | 1 | 1 | 2 | Reset your password | — |
| `/strategy-builder` | 1/4 | 754 | 0 | 0 | 0 | 1 | 0 | 4 | Strategy Builder; WHERE TO NEXT | — |
| `/support-console` | 1/4 | 818 | 0 | 0 | 0 | 2 | 0 | 2 | Support console; WAITING ON A PERSON; WHERE TO NEXT | — |
| `/affiliate` | 1/4 | 901 | 0 | 0 | 0 | 1 | 0 | 4 | Affiliate Program; Earn by referring traders; WHERE TO NEXT | — |
| `/privacy` | 1/4 | 4878 | 0 | 0 | 0 | 0 | 0 | 5 | How we handle your data; 1. Information We Collect; 2. How W | — |
| `/login` | 2/4 | 156 | 0 | 0 | 1 | 2 | 2 | 6 | — | — |
| `/*` | 2/4 | 156 | 0 | 0 | 1 | 2 | 2 | 6 | — | — |
| `/register` | 2/4 | 251 | 0 | 0 | 1 | 3 | 4 | 4 | — | — |
| `/profile/:id` | 2/4 | 656 | 0 | 0 | 0 | 1 | 0 | 4 | Profile; WHERE TO NEXT | empty_state |
| `/news` | 2/4 | 804 | 0 | 0 | 2 | 1 | 0 | 4 | News & Sentiment; WHERE TO NEXT | — |
| `/2fa-setup` | 2/4 | 824 | 0 | 0 | 1 | 1 | 0 | 11 | Two-Factor Authentication; Enable Two-Factor Authentication | — |
| `/support` | 2/4 | 838 | 0 | 0 | 0 | 1 | 0 | 4 | Support; MY TICKETS; WHERE TO NEXT | empty_state |
| `/profile` | 2/4 | 847 | 0 | 0 | 0 | 4 | 1 | 5 | superadmin; WHERE TO NEXT | — |
| `/ml-ops` | 2/4 | 919 | 0 | 0 | 0 | 2 | 0 | 6 | ML-Ops; Shadow Models; Retrain / Promotion History; WHERE TO | empty_state |
| `/notifications` | 2/4 | 929 | 0 | 0 | 0 | 8 | 0 | 4 | Notifications; WHERE TO NEXT | — |
| `/replay` | 2/4 | 973 | 0 | 0 | 4 | 2 | 0 | 14 | Market Replay; WHERE TO NEXT | — |
| `/positions/:id` | 2/4 | 977 | 0 | 0 | 1 | 0 | 0 | 9 | Position; WHERE TO NEXT | — |
| `/community` | 2/4 | 1166 | 0 | 0 | 1 | 1 | 0 | 11 | Community; WHERE TO NEXT | — |
| `/account` | 2/4 | 1456 | 0 | 0 | 1 | 1 | 0 | 16 | Account; WHERE TO NEXT | — |
| `/ai` | 2/4 | 1486 | 0 | 0 | 2 | 1 | 0 | 14 | AI; WHERE TO NEXT | — |
| `/operations` | 2/4 | 1558 | 0 | 0 | 1 | 1 | 0 | 17 | Operations; WHERE TO NEXT | — |
| `/kyc` | 2/4 | 1701 | 0 | 0 | 0 | 12 | 5 | 11 | Identity Verification (KYC); Upload Documents; WHERE TO NEXT | — |
| `/analytics` | 2/4 | 1889 | 0 | 0 | 3 | 1 | 0 | 20 | Analytics; WHERE TO NEXT | — |
| `/admin` | 2/4 | 2080 | 0 | 0 | 0 | 14 | 3 | 2 | Admin Panel; WHERE TO NEXT | — |
| `/system-status` | 2/4 | 2163 | 0 | 0 | 1 | 2 | 0 | 5 | System Status; TRADING READINESS; WHERE TO NEXT | — |
| `/dashboard` | 2/4 | 2166 | 1 | 7 | 4 | 0 | 0 | 57 | Dashboard; LIVE EQUITY CURVE; OPEN POSITIONS; ACTIVE SIGNALS | — |
| `/home` | 2/4 | 2166 | 1 | 7 | 4 | 0 | 0 | 57 | Dashboard; LIVE EQUITY CURVE; OPEN POSITIONS; ACTIVE SIGNALS | — |
| `/status` | 2/4 | 2171 | 0 | 0 | 1 | 2 | 0 | 5 | System Status; TRADING READINESS; WHERE TO NEXT | — |
| `/marketplace` | 2/4 | 2787 | 0 | 0 | 0 | 10 | 2 | 4 | Strategy Marketplace; Golden Cross Trend; RSI Mean Reversion | — |
| `/intelligence` | 2/4 | 2813 | 0 | 0 | 0 | 34 | 0 | 5 | Command center; XAUUSD forecast surface; What the brain is c | — |
| `/academy` | 2/4 | 3642 | 0 | 0 | 0 | 15 | 0 | 6 | HOPEFX Academy; WHERE TO NEXT | — |
| `/risk-disclosure` | 2/4 | 4703 | 0 | 0 | 0 | 4 | 0 | 2 | Risk Disclosure; General Risk Warning; AI Signal Risk; Lever | — |
| `/terms` | 2/4 | 4758 | 0 | 0 | 0 | 4 | 0 | 2 | Terms of Service; 1. Acceptance of Terms; 2. Eligibility; 3. | — |
| `/` | 2/4 | 5232 | 0 | 0 | 2 | 2 | 0 | 41 | Trade gold & forex with institutional-grade AI; Everything y | — |
| `/landing` | 2/4 | 5232 | 0 | 0 | 2 | 2 | 0 | 41 | Trade gold & forex with institutional-grade AI; Everything y | — |
| `/ai-core` | 2/4 | 7220 | 0 | 0 | 0 | 19 | 5 | 8 | AI Core; Control plane at a glance; Defensive intelligence;  | — |
| `/onboarding` | 3/4 | 319 | 0 | 0 | 1 | 6 | 0 | 0 | HOPEFX Setup; Connect your broker | — |
| `/chat` | 3/4 | 759 | 0 | 0 | 0 | 3 | 1 | 4 | Chat; Chat; WHERE TO NEXT | empty_state |
| `/teams` | 3/4 | 807 | 0 | 0 | 0 | 3 | 0 | 4 | Teams; WHERE TO NEXT | empty_state |
| `/copy-trading` | 3/4 | 865 | 0 | 0 | 0 | 3 | 1 | 4 | Copy Trading Marketplace; WHERE TO NEXT | empty_state |
| `/alerts` | 3/4 | 912 | 0 | 0 | 0 | 5 | 0 | 4 | Price Alerts; WHERE TO NEXT | empty_state |
| `/walk-forward` | 3/4 | 939 | 0 | 0 | 5 | 2 | 0 | 4 | Walk-Forward Validation; WHERE TO NEXT | empty_state |
| `/security` | 3/4 | 955 | 0 | 0 | 1 | 5 | 0 | 6 | Security Operations; WHERE TO NEXT | — |
| `/orders` | 3/4 | 964 | 0 | 0 | 0 | 5 | 0 | 4 | Orders; WHERE TO NEXT | empty_state |
| `/calendar` | 3/4 | 974 | 0 | 0 | 2 | 5 | 0 | 4 | Economic Calendar; WHERE TO NEXT | — |
| `/research` | 3/4 | 1043 | 0 | 0 | 2 | 2 | 0 | 8 | Research; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/prop-firm` | 3/4 | 1119 | 0 | 0 | 2 | 6 | 0 | 4 | Prop Firm Challenge Tracker; WHERE TO NEXT | — |
| `/checkout` | 3/4 | 1283 | 0 | 0 | 2 | 4 | 0 | 12 | Crypto Checkout; 1. Choose a plan; 2. Choose cryptocurrency; | — |
| `/indicators` | 3/4 | 1310 | 1 | 7 | 5 | 8 | 5 | 17 | Custom Indicator Builder; WHERE TO NEXT | — |
| `/ab-testing` | 3/4 | 1340 | 0 | 0 | 3 | 3 | 4 | 8 | Strategy A/B Testing; WHERE TO NEXT; WHERE TO NEXT | — |
| `/watchlist` | 3/4 | 1356 | 0 | 0 | 1 | 1 | 1 | 11 | Watchlist; TRACKED SYMBOLS; WHERE TO NEXT | empty_state |
| `/mobile` | 3/4 | 1377 | 0 | 0 | 1 | 2 | 1 | 14 | Mobile App; Mobile Features; Push Notifications; Active Mobi | — |
| `/trading` | 3/4 | 1429 | 1 | 7 | 2 | 25 | 1 | 5 | WHERE TO NEXT | empty_state |
| `/ai-chart` | 3/4 | 1430 | 1 | 7 | 2 | 25 | 1 | 5 | WHERE TO NEXT | empty_state |
| `/ai-charts` | 3/4 | 1430 | 1 | 7 | 2 | 25 | 1 | 5 | WHERE TO NEXT | empty_state |
| `/wallet` | 3/4 | 1464 | 0 | 0 | 1 | 6 | 0 | 23 | Wallet & Payments; WHERE TO NEXT; WHERE TO NEXT | — |
| `/pnl` | 3/4 | 1491 | 0 | 0 | 3 | 2 | 0 | 20 | P&L breakdown; Equity Curve; Drawdown Curve; Auditable Trade | empty_state |
| `/performance` | 3/4 | 1534 | 0 | 0 | 6 | 8 | 0 | 24 | Performance; Equity Curve; WHERE TO NEXT | — |
| `/trade` | 3/4 | 1546 | 0 | 0 | 2 | 24 | 3 | 15 | Trade; WHERE TO NEXT | — |
| `/correlation` | 3/4 | 1589 | 0 | 0 | 1 | 8 | 0 | 4 | Correlation & Sentiment; WHERE TO NEXT | — |
| `/terminal` | 3/4 | 1592 | 1 | 7 | 1 | 37 | 6 | 5 | HOPEFX TERMINAL; WHERE TO NEXT | — |
| `/elite` | 3/4 | 1671 | 0 | 0 | 0 | 5 | 10 | 5 | Elite Hub; WHERE TO NEXT | empty_state |
| `/docs` | 3/4 | 1847 | 0 | 0 | 2 | 6 | 1 | 52 | HOPEFX Documentation; Frequently Asked Questions; WHERE TO N | — |
| `/backtest` | 3/4 | 1958 | 0 | 0 | 1 | 9 | 3 | 9 | AI Strategy Generator; WHERE TO NEXT | — |
| `/ai-strategy` | 3/4 | 1975 | 0 | 0 | 1 | 9 | 3 | 9 | AI Strategy Generator; WHERE TO NEXT | — |
| `/risk-calculator` | 3/4 | 1977 | 0 | 0 | 1 | 1 | 7 | 10 | Risk / Reward Calculator; WHERE TO NEXT | — |
| `/risk-calc` | 3/4 | 1977 | 0 | 0 | 1 | 1 | 7 | 10 | Risk / Reward Calculator; WHERE TO NEXT | — |
| `/nuclear` | 3/4 | 2179 | 2 | 14 | 2 | 4 | 0 | 19 | Nuclear AI Dashboard; WHERE TO NEXT | — |
| `/superadmin` | 3/4 | 2185 | 1 | 0 | 2 | 44 | 1 | 13 | Super Admin; WHERE TO NEXT | — |
| `/master-control` | 3/4 | 2261 | 1 | 0 | 2 | 44 | 1 | 13 | Super Admin; WHERE TO NEXT | — |
| `/ai-assistant` | 3/4 | 2278 | 0 | 0 | 0 | 12 | 2 | 9 | AI Assistant; AI Assistant; WHERE TO NEXT | empty_state |
| `/settings` | 3/4 | 2349 | 0 | 0 | 2 | 65 | 8 | 5 | Settings; Profile; WHERE TO NEXT | — |
| `/pricing` | 3/4 | 2466 | 0 | 0 | 1 | 16 | 0 | 11 | Pricing; Simple, transparent pricing; Commission rates by pl | — |
| `/geopolitical` | 3/4 | 2508 | 0 | 0 | 4 | 25 | 0 | 25 | Geopolitical Risk Intelligence; WHERE TO NEXT; WHERE TO NEXT | — |
| `/upgrade` | 3/4 | 2768 | 0 | 0 | 1 | 16 | 0 | 11 | Pricing; Simple, transparent pricing; Commission rates by pl | — |
| `/audit` | 3/4 | 3127 | 1 | 0 | 0 | 8 | 2 | 2 | Audit Log; WHERE TO NEXT | — |
| `/audit-log` | 3/4 | 3127 | 1 | 0 | 0 | 8 | 2 | 2 | Audit Log; WHERE TO NEXT | — |
| `/pattern-detector` | 3/4 | 6559 | 0 | 0 | 1 | 30 | 2 | 8 | Pattern Detector; WHERE TO NEXT; WHERE TO NEXT | — |
| `/whitelabel` | 4/4 | 908 | 0 | 0 | 1 | 7 | 0 | 2 | Whitelabel Tenants; WHERE TO NEXT | empty_state |
| `/sub-accounts` | 4/4 | 1025 | 0 | 0 | 1 | 5 | 0 | 4 | Sub-Accounts & Teams; Sub-Accounts; Teams; WHERE TO NEXT | empty_state |
| `/auto-heal` | 4/4 | 1051 | 0 | 0 | 1 | 5 | 0 | 2 | Auto-Heal & Antivirus; WHERE TO NEXT | empty_state,error_state |
| `/transparency` | 4/4 | 1105 | 0 | 0 | 2 | 5 | 0 | 7 | Transparency; Recent Decisions; Audit Log; WHERE TO NEXT | empty_state |
| `/leaderboard` | 4/4 | 1130 | 0 | 0 | 2 | 3 | 0 | 23 | Global Leaderboard; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/signals` | 4/4 | 1223 | 0 | 0 | 1 | 7 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/feed` | 4/4 | 1223 | 0 | 0 | 1 | 7 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/social` | 4/4 | 1223 | 0 | 0 | 1 | 7 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/social-feed` | 4/4 | 1223 | 0 | 0 | 1 | 7 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/journal` | 4/4 | 1250 | 0 | 0 | 1 | 6 | 1 | 9 | Trade journal; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/tca` | 4/4 | 1451 | 0 | 0 | 4 | 7 | 3 | 8 | Transaction Cost Analysis; WHERE TO NEXT; WHERE TO NEXT | empty_state |
| `/portfolio` | 4/4 | 1801 | 0 | 0 | 2 | 17 | 3 | 40 | Portfolio; WHERE TO NEXT | empty_state |
| `/system-reliability` | 4/4 | 2456 | 0 | 0 | 1 | 29 | 0 | 14 | System Reliability Dashboard; System Reliability Dashboard;  | error_state |
| `/reliability` | 4/4 | 2457 | 0 | 0 | 1 | 29 | 0 | 14 | System Reliability Dashboard; System Reliability Dashboard;  | error_state |
| `/ai-chart-dashboard` | 4/4 | 2582 | 6 | 42 | 6 | 21 | 0 | 15 | AI Chart Dashboard; WHERE TO NEXT | error_state |
| `/observability` | 4/4 | 3018 | 0 | 0 | 4 | 76 | 0 | 70 | Observability; Services; Recent Alerts; WHERE TO NEXT | error_state |
| `/bot` | 4/4 | 3761 | 0 | 0 | 1 | 12 | 1 | 10 | Bot Operations; WHERE TO NEXT | empty_state |
