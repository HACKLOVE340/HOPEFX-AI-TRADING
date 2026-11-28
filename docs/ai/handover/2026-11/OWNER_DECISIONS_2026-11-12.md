> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# Owner decisions, 2026-11-12 (picked from the question popups)

1. Owner identity for self-approval: reuse superadmin + FRESH 2FA at the moment of approval (not the stored flag).
   Assistant caveat: this lets every superadmin self-approve; recommended to limit to one named account in config. Not yet confirmed by owner.
2. Authorized scans and red-team closure: stay TWO-PERSON (no self-approval).
3. Terminal isolation: separate VM. No VM host exists in the build environment, so design only until a host is provided.
4. 3D department world lives inside AI Core.
5. Mixamo models: first artifact link must be set PRIVATE by the owner (Share menu); models for private review only; swap for clearly licensed models before shipping.
6. Weekly review: in-app list of self_approved actions + weekly digest; owner acknowledges; unacknowledged week shows a warning.
7. Terminal recordings kept 1 year; only the owner clears the kill switch (fresh 2FA).
8. Camera consent: stored consent with a revoke button. Needs a privacy design and retention rules BEFORE build; remove hard-coded consented:true in VisualIntelligenceWorkspaces.tsx.

Still open: AI_ZERO_RETENTION/egress default, geospatial provider, canonical live-mode check, real-time planet name, what "LLC" meant, PR #414 merge route, terminal VM host/egress allowlist.

## 2026-11-19 additions

9. Front-end layers / design: the owner says: "You should record this if we are going to change our front-end
   user interface layers, design and other things. You should use this getLayers.ai www.getlayers.ai. You should
   use it. Just remember." RECORDED IN HIS WORDS. UNVERIFIED: what the product does, its licence, pricing, data
   handling or how it would integrate. Evaluate it (read its own pages) before any adoption; adoption is also
   subject to the repo's front-end rules (token layer, PageShell, accessibility, no new runtime egress without
   the egress policy).
10. Consolidation: the owner wants ONE solid branch. Three new diverging branches exist (integration/controlled-
    full-consolidation-2026-11-15, arena/366e09af, arena/baccd4c0); all contain the working branch. Plan: merge
    them into the working branch in a throwaway worktree, resolve conflicts carefully, verify, push without force.
