> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# COPY_AUDIT (read-only; worktree fa388ac65, behind origin by 12 commits)
Candidates (all hard-coded, none settings-served):
1 frontend/src/pages/LandingPage.tsx:526 badge "AI-Powered Trading Platform"; :538-541 H1 "Trade gold & forex with institutional-grade AI"; :550 sub "HOPEFX combines machine learning, macro data feeds, and automated risk management..." (route /)
2 LandingPage.tsx:1050 footer "AI-powered gold and forex trading platform. Institutional-grade tools for independent traders."; :1293 twitter meta
3 templates/about.html:85-89 (Jinja) "HOPEFX is an institutional-grade AI trading platform built for gold and forex markets... same edge as professional trading desks."
4 pages/Login.tsx:180 "AI-Powered Trading Platform"; Register.tsx:276 "Create your free account"
5 ai/assistant/platform_facts.md:14 "HOPEFX is an AI-assisted trading platform focused on XAUUSD..." (feeds chat)
6 components/sidebar/navConfig.ts:142-157 group descriptions
Four best matches: 1, 2, 3, 5 (4 is the Login tagline).
Admin: api/superadmin/platform.py:555-640 GET/PATCH /platform/config, PUT /config/full (free-form dict, no validation), POST /broadcast; _shared.py:290-309 PlatformConfigBody has announcement_enabled/text/type; editors PlatformConfiguration.tsx:905, PlatformSection.tsx, AdminSettingsSection.tsx. Grep finds NO renderer of announcement_text: stored, shown nowhere. No rotation, interval, order, per-surface field.
Gate/audit: _require_superadmin = require_superadmin_2fa (_shared.py:57); _log_superadmin_action audits keys only. No length/HTML/moderation check on text. React escapes text; no dangerouslySetInnerHTML found; templates/*.html UNVERIFIED for autoescape.
Constraints: OWNER_DIRECTIVES 7 (not colour alone), 12; ai/redteam/moderation.py:71 moderate() (promotion abuse) exists, unused here; CLAUDE.md no fabricated figures; WCAG 2.2.2 doc docs/ai/research/2026-10-17/deep/12-66-wcag22.md; presence stops animation under reduced motion.
Design: table/JSON key site_copy {surface, slot, items[{id,text,enabled,order}], rotate:{enabled,interval_s>=8}}; moderate()+length cap on save; audit; frontend hook shows item 0 static under reduced-motion, pause button, aria-live off.
