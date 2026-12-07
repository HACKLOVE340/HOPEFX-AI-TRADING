> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# Owner backlog notes (kept so they are not lost; not started)

Recorded 2026-11-12 from the owner, during the AI presence work:

1. **Real-time geometric planet in the "defence layer".** The owner says it exists and that the presence planets
   should work with it. NOT FOUND in the repo by name. The only planet code located is
   `frontend/src/hub/AIHubThreeScene.tsx` (two rotating spheres). Need the owner to name the component or page.
   Prototype planets are being built as a reusable, data-ready factory so a real-time planet can plug in later.
2. **Defence layer: "not activated".** Status per the owner: built but not switched on. Needs an audit of what exists and
   what activating it would mean. No activation without the owner's authorisation (repo rule: nothing safety-related
   is switched on by finishing a build).
3. **Terminal: needed, not built yet.** Note the repo's existing decision: no free terminal for the AI/admin; a fixed
   set of admin jobs (`api/admin_jobs.py`, no shell) and the frontend `/terminal` page is the one page off the
   PageShell by owner decision. Any new terminal needs a design decision and the flow-prototype approval first.

Status: parked by the owner ("let's leave those aside"). Revisit when asked.
