# Per-page institutional depth — content-scoped capture

Source: `anatomy-final3.json` (96 captured route entries in this run), superadmin session, content area only (`<main>`). Rubric: `analyze-anatomy.py`; benchmarks: `RESEARCH-notebook.md`.

| Floor | Meaning | Pages failing |
|---|---|---|
| F1 | live data surface (table/canvas/chart in content) | 5 of 96 |
| F2 | >=2 content headings | 5 of 96 |
| F3 | >=3 in-page controls | 1 of 96 |
| F5 | explicit loading/empty/error/denied state | 4 of 96 |
| F4 | drill-down link to a detail route (supplemental) | 0 failing of 0 measured; 96 pending |

Scores (of the 4 historical floors; F4 supplemental, not added to the denominator): 0/4 = 1 page, 1/4 = 1 page, 2/4 = 2 pages, 3/4 = 4 pages, 4/4 = 88 pages

## Pages, weakest first

| Route | Score (/4) | chars | tbl | canv | charts | btn | inp | links | headings | states | F4 (supplemental) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `/reset-password` | 0/4 | 126 | 0 | 0 | 0 | 0 | 0 | 2 | Invalid reset link | — | pending |
| `/forgot-password` | 1/4 | 139 | 0 | 0 | 0 | 1 | 1 | 2 | Reset your password | — | pending |
| `/risk-disclosure` | 2/4 | 4703 | 0 | 0 | 0 | 4 | 0 | 2 | Risk Disclosure; General Risk Warning; AI Signal Risk; Lever | — | pending |
| `/terms` | 2/4 | 4758 | 0 | 0 | 0 | 4 | 0 | 2 | Terms of Service; 1. Acceptance of Terms; 2. Eligibility; 3. | — | pending |
| `/login` | 3/4 | 379 | 1 | 1 | 1 | 8 | 2 | 6 | — | empty_state,error_state | pending |
| `/register` | 3/4 | 478 | 1 | 1 | 1 | 9 | 4 | 4 | — | empty_state,error_state | pending |
| `/this-page-does-not-exist` | 3/4 | 740 | 1 | 1 | 1 | 13 | 0 | 0 | Page not found | empty_state,error_state | pending |
| `/ai-assistant` | 3/4 | 2715 | 0 | 0 | 0 | 12 | 2 | 9 | AI Assistant; AI Assistant; WHERE TO NEXT | empty_state | pending |
| `/onboarding` | 4/4 | 588 | 1 | 1 | 1 | 12 | 0 | 0 | HOPEFX Setup; Connect your broker | empty_state,error_state | pending |
| `/profile/:id` | 4/4 | 989 | 1 | 1 | 0 | 8 | 0 | 4 | Profile; WHERE TO NEXT | empty_state,error_state | pending |
| `/chat` | 4/4 | 1056 | 1 | 1 | 0 | 10 | 1 | 4 | Chat; Chat; WHERE TO NEXT | empty_state,error_state | pending |
| `/news` | 4/4 | 1058 | 1 | 1 | 1 | 8 | 0 | 4 | News & Sentiment; WHERE TO NEXT | empty_state,error_state | pending |
| `/strategy-builder` | 4/4 | 1070 | 1 | 1 | 0 | 8 | 0 | 4 | Strategy Builder; WHERE TO NEXT | empty_state,error_state | pending |
| `/2fa-setup` | 4/4 | 1096 | 1 | 1 | 1 | 8 | 0 | 11 | Two-Factor Authentication; Enable Two-Factor Authentication | empty_state,error_state | pending |
| `/support` | 4/4 | 1126 | 1 | 1 | 0 | 8 | 0 | 4 | Support; MY TICKETS; WHERE TO NEXT | empty_state,error_state | pending |
| `/support-console` | 4/4 | 1127 | 1 | 1 | 0 | 9 | 0 | 2 | Support console; WAITING ON A PERSON; WHERE TO NEXT | empty_state | pending |
| `/teams` | 4/4 | 1131 | 1 | 1 | 0 | 11 | 0 | 4 | Teams; WHERE TO NEXT | empty_state,error_state | pending |
| `/copy-trading` | 4/4 | 1157 | 1 | 1 | 0 | 10 | 1 | 4 | Copy Trading Marketplace; WHERE TO NEXT | empty_state,error_state | pending |
| `/whitelabel` | 4/4 | 1185 | 1 | 1 | 1 | 13 | 0 | 2 | Whitelabel Tenants; WHERE TO NEXT | empty_state | pending |
| `/notifications` | 4/4 | 1194 | 1 | 1 | 0 | 14 | 0 | 4 | Notifications; WHERE TO NEXT | empty_state,error_state | pending |
| `/profile` | 4/4 | 1238 | 1 | 1 | 0 | 11 | 1 | 5 | superadmin; WHERE TO NEXT | empty_state | pending |
| `/ml-ops` | 4/4 | 1244 | 1 | 1 | 0 | 10 | 0 | 6 | ML-Ops; Shadow Models; Retrain / Promotion History; WHERE TO | empty_state,error_state | pending |
| `/calendar` | 4/4 | 1245 | 1 | 1 | 2 | 13 | 0 | 4 | Economic Calendar; WHERE TO NEXT | empty_state,error_state | pending |
| `/walk-forward` | 4/4 | 1247 | 1 | 1 | 4 | 8 | 0 | 4 | Walk-Forward Validation; WHERE TO NEXT | empty_state,error_state | pending |
| `/positions/:id` | 4/4 | 1251 | 1 | 1 | 1 | 6 | 0 | 9 | Position; WHERE TO NEXT | empty_state,error_state | pending |
| `/sub-accounts` | 4/4 | 1296 | 1 | 1 | 1 | 12 | 0 | 4 | Sub-Accounts & Teams; Sub-Accounts; Teams; WHERE TO NEXT | empty_state,error_state | pending |
| `/research` | 4/4 | 1299 | 1 | 1 | 2 | 9 | 0 | 8 | Research; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/security` | 4/4 | 1328 | 1 | 1 | 1 | 14 | 0 | 6 | Security Operations; WHERE TO NEXT | empty_state,error_state | pending |
| `/affiliate` | 4/4 | 1330 | 1 | 1 | 0 | 10 | 0 | 4 | Affiliate Program; Earn by referring traders; WHERE TO NEXT | empty_state | pending |
| `/leaderboard` | 4/4 | 1407 | 1 | 1 | 2 | 9 | 0 | 23 | Global Leaderboard; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/auto-heal` | 4/4 | 1422 | 1 | 1 | 1 | 15 | 0 | 2 | Auto-Heal & Antivirus; WHERE TO NEXT | empty_state,error_state | pending |
| `/transparency` | 4/4 | 1444 | 1 | 1 | 1 | 13 | 0 | 7 | Transparency; Recent Decisions; Audit Log; WHERE TO NEXT | empty_state,error_state | pending |
| `/prop-firm` | 4/4 | 1508 | 1 | 1 | 2 | 15 | 0 | 4 | Prop Firm Challenge Tracker; WHERE TO NEXT | empty_state,error_state | pending |
| `/journal` | 4/4 | 1558 | 1 | 1 | 1 | 15 | 1 | 9 | Trade journal; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/signals` | 4/4 | 1591 | 1 | 1 | 1 | 27 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/feed` | 4/4 | 1591 | 1 | 1 | 1 | 27 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/social` | 4/4 | 1591 | 1 | 1 | 1 | 27 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/social-feed` | 4/4 | 1592 | 1 | 1 | 1 | 27 | 1 | 11 | Community signal feed; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/checkout` | 4/4 | 1601 | 1 | 1 | 2 | 12 | 0 | 12 | Crypto Checkout; 1. Choose a plan; 2. Choose cryptocurrency; | empty_state,error_state | pending |
| `/community` | 4/4 | 1629 | 1 | 1 | 1 | 8 | 0 | 11 | Community; Community — the ranking and the copying; WHERE TO | empty_state | pending |
| `/replay` | 4/4 | 1658 | 2 | 1 | 3 | 10 | 0 | 14 | Market Replay; WHERE TO NEXT | empty_state | pending |
| `/indicators` | 4/4 | 1681 | 2 | 8 | 4 | 14 | 5 | 17 | Custom Indicator Builder; WHERE TO NEXT | empty_state | pending |
| `/ab-testing` | 4/4 | 1708 | 1 | 1 | 3 | 9 | 4 | 8 | Strategy A/B Testing; WHERE TO NEXT; WHERE TO NEXT | empty_state | pending |
| `/mobile` | 4/4 | 1715 | 1 | 1 | 1 | 10 | 1 | 14 | Mobile App; Mobile Features; Push Notifications; Active Mobi | empty_state,error_state | pending |
| `/tca` | 4/4 | 1758 | 1 | 1 | 4 | 15 | 3 | 8 | Transaction Cost Analysis; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/alerts` | 4/4 | 1864 | 2 | 1 | 0 | 14 | 0 | 4 | Price Alerts; ALERT BOARD; WHERE TO NEXT | empty_state | pending |
| `/orders` | 4/4 | 1918 | 2 | 1 | 0 | 17 | 3 | 4 | Orders; Order book — spatial record view; WHERE TO NEXT | empty_state | pending |
| `/account` | 4/4 | 1943 | 1 | 1 | 1 | 10 | 0 | 16 | Account; Account — what is stored right now; WHERE TO NEXT | empty_state | pending |
| `/performance` | 4/4 | 1976 | 1 | 1 | 5 | 17 | 0 | 24 | Performance; Equity Curve; WHERE TO NEXT | empty_state,error_state | pending |
| `/kyc` | 4/4 | 2007 | 1 | 1 | 0 | 18 | 5 | 11 | Identity Verification (KYC); Upload Documents; WHERE TO NEXT | empty_state,error_state | pending |
| `/elite` | 4/4 | 2037 | 1 | 1 | 0 | 13 | 10 | 5 | Elite Hub; WHERE TO NEXT | empty_state | pending |
| `/ai` | 4/4 | 2059 | 1 | 1 | 2 | 8 | 0 | 15 | AI; AI hub — what the desk is running; WHERE TO NEXT | empty_state | pending |
| `/docs` | 4/4 | 2109 | 1 | 1 | 2 | 42 | 1 | 22 | HOPEFX Documentation; Frequently Asked Questions; WHERE TO N | empty_state | pending |
| `/risk-calculator` | 4/4 | 2268 | 1 | 1 | 2 | 8 | 7 | 10 | Risk / Reward Calculator; WHERE TO NEXT | empty_state | pending |
| `/risk-calc` | 4/4 | 2268 | 1 | 1 | 2 | 8 | 7 | 10 | Risk / Reward Calculator; WHERE TO NEXT | empty_state | pending |
| `/ai-chart` | 4/4 | 2475 | 1 | 7 | 2 | 25 | 1 | 6 | Live chart — price, AI annotations, levels; WHERE TO NEXT | empty_state | pending |
| `/ai-charts` | 4/4 | 2475 | 1 | 7 | 2 | 25 | 1 | 6 | Live chart — price, AI annotations, levels; WHERE TO NEXT | empty_state | pending |
| `/pnl` | 4/4 | 2497 | 2 | 2 | 3 | 21 | 0 | 20 | P&L breakdown; Equity Curve; Drawdown Curve; Auditable Trade | empty_state | pending |
| `/correlation` | 4/4 | 2505 | 2 | 2 | 2 | 24 | 0 | 4 | Correlation & Sentiment; WHERE TO NEXT | empty_state | pending |
| `/system-reliability` | 4/4 | 2512 | 0 | 0 | 1 | 29 | 0 | 14 | System Reliability Dashboard; System Reliability Dashboard;  | error_state | pending |
| `/reliability` | 4/4 | 2514 | 0 | 0 | 1 | 29 | 0 | 14 | System Reliability Dashboard; System Reliability Dashboard;  | error_state | pending |
| `/wallet` | 4/4 | 2541 | 2 | 2 | 1 | 27 | 0 | 23 | Wallet & Payments; WALLET BOARD; WHERE TO NEXT; WHERE TO NEX | empty_state | pending |
| `/pricing` | 4/4 | 2676 | 1 | 1 | 1 | 23 | 0 | 11 | Pricing; Simple, transparent pricing; Commission rates by pl | empty_state,error_state | pending |
| `/watchlist` | 4/4 | 2681 | 3 | 2 | 1 | 40 | 5 | 9 | Watchlist; WATCH BOARD; TRACKED SYMBOLS; WHERE TO NEXT | empty_state | pending |
| `/system-status` | 4/4 | 2705 | 1 | 1 | 1 | 12 | 0 | 5 | System Status; TRADING READINESS; WHERE TO NEXT | empty_state | pending |
| `/status` | 4/4 | 2711 | 1 | 1 | 1 | 12 | 0 | 5 | System Status; TRADING READINESS; WHERE TO NEXT | empty_state | pending |
| `/analytics` | 4/4 | 2782 | 1 | 1 | 3 | 13 | 0 | 21 | Analytics; What the curve is made of; WHERE TO NEXT | empty_state | pending |
| `/settings` | 4/4 | 2883 | 1 | 1 | 2 | 76 | 8 | 5 | Settings; Profile; WHERE TO NEXT | empty_state | pending |
| `/backtest` | 4/4 | 2891 | 1 | 1 | 2 | 30 | 7 | 4 | Backtest; Run; Runs on this deployment; All available symbol | empty_state,error_state | pending |
| `/ai-strategy` | 4/4 | 2892 | 1 | 1 | 1 | 16 | 3 | 10 | AI Strategy Generator; WHERE TO NEXT | empty_state | pending |
| `/geopolitical` | 4/4 | 2939 | 1 | 1 | 4 | 33 | 0 | 25 | Geopolitical Risk Intelligence; WHERE TO NEXT; WHERE TO NEXT | empty_state,error_state | pending |
| `/upgrade` | 4/4 | 3004 | 1 | 1 | 1 | 23 | 0 | 11 | Pricing; Simple, transparent pricing; Commission rates by pl | empty_state,error_state | pending |
| `/operations` | 4/4 | 3009 | 1 | 1 | 1 | 33 | 0 | 20 | Operations; Control plane — operated here; WHERE TO NEXT | empty_state | pending |
| `/terminal` | 4/4 | 3034 | 2 | 8 | 1 | 47 | 9 | 7 | HOPEFX TERMINAL; WHERE TO NEXT | empty_state | pending |
| `/portfolio` | 4/4 | 3042 | 2 | 1 | 2 | 27 | 6 | 42 | Portfolio; WHERE TO NEXT | empty_state | pending |
| `/nuclear` | 4/4 | 3205 | 3 | 15 | 2 | 17 | 0 | 18 | Nuclear AI Dashboard; WHERE TO NEXT | empty_state | pending |
| `/marketplace` | 4/4 | 3230 | 1 | 1 | 0 | 19 | 2 | 4 | Strategy Marketplace; Golden Cross Trend; RSI Mean Reversion | empty_state | pending |
| `/dashboard` | 4/4 | 3545 | 2 | 8 | 4 | 29 | 1 | 54 | Dashboard; The desk — account, limits, decisions; LIVE EQUIT | empty_state | pending |
| `/home` | 4/4 | 3547 | 2 | 8 | 4 | 29 | 1 | 54 | Dashboard; The desk — account, limits, decisions; LIVE EQUIT | empty_state | pending |
| `/trade` | 4/4 | 3580 | 2 | 2 | 2 | 45 | 9 | 19 | Trade; WHERE TO NEXT | empty_state,error_state | pending |
| `/master-control` | 4/4 | 3581 | 3 | 2 | 2 | 65 | 1 | 13 | Super Admin; WHERE TO NEXT | empty_state | pending |
| `/ai-chart-dashboard` | 4/4 | 3666 | 7 | 43 | 6 | 46 | 0 | 16 | AI Chart Dashboard; WHERE TO NEXT | empty_state | pending |
| `/trading` | 4/4 | 3733 | 2 | 2 | 3 | 45 | 9 | 19 | Trade; WHERE TO NEXT | empty_state | pending |
| `/observability` | 4/4 | 3749 | 1 | 1 | 4 | 84 | 0 | 70 | Observability; Services; Recent Alerts; WHERE TO NEXT | empty_state,error_state | pending |
| `/superadmin` | 4/4 | 3772 | 3 | 2 | 3 | 65 | 1 | 15 | Super Admin; WHERE TO NEXT | empty_state | pending |
| `/academy` | 4/4 | 3941 | 1 | 1 | 0 | 22 | 0 | 6 | HOPEFX Academy; WHERE TO NEXT | empty_state,error_state | pending |
| `/bot` | 4/4 | 4237 | 1 | 1 | 1 | 23 | 1 | 9 | Bot Operations; WHERE TO NEXT | empty_state | pending |
| `/intelligence` | 4/4 | 4507 | 2 | 2 | 0 | 39 | 1 | 27 | Command center; XAUUSD session surface; What the brain is co | empty_state | pending |
| `/privacy` | 4/4 | 5103 | 1 | 1 | 0 | 6 | 0 | 5 | How we handle your data; 1. Information We Collect; 2. How W | empty_state,error_state | pending |
| `/` | 4/4 | 5523 | 1 | 1 | 2 | 9 | 0 | 41 | Trade gold & forex with institutional-grade AI; Everything y | empty_state,error_state | pending |
| `/landing` | 4/4 | 5523 | 1 | 1 | 2 | 9 | 0 | 41 | Trade gold & forex with institutional-grade AI; Everything y | empty_state,error_state | pending |
| `/admin` | 4/4 | 5701 | 1 | 1 | 0 | 23 | 3 | 2 | Admin Panel; WHERE TO NEXT | empty_state,error_state | pending |
| `/pattern-detector` | 4/4 | 6909 | 1 | 1 | 1 | 36 | 2 | 8 | Pattern Detector; WHERE TO NEXT; WHERE TO NEXT | empty_state | pending |
| `/ai-core` | 4/4 | 10614 | 1 | 1 | 0 | 30 | 5 | 9 | AI Core; Control plane at a glance; Defensive intelligence;  | empty_state | pending |
| `/audit` | 4/4 | 25111 | 2 | 1 | 0 | 15 | 2 | 2 | Audit Log; WHERE TO NEXT | empty_state,error_state | pending |
| `/audit-log` | 4/4 | 25111 | 2 | 1 | 0 | 15 | 2 | 2 | Audit Log; WHERE TO NEXT | empty_state,error_state | pending |
