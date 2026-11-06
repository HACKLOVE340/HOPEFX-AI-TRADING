# Owner directives: standing instructions for AI and design work

These are the owner's standing instructions. They apply to every session and
every agent working in this repository. They were given in conversation on
2026-10-23 and are recorded here so they do not depend on any one session.
Change an entry only when the owner revises it in writing.

## Architecture

1. **AI Core is the main hub.** It is the only surface that talks to every
   other page and department. Everything AI goes into AI Core. The separate
   AI Hub (`/ai`, the spatial scene) is retired. Do not add features to it.
2. **Read-only and no external execution.** Keep the boundary. Writes are
   governed: operator-scoped and approval-gated. Do not remove a refusal
   without written sign-off from the owner.
3. **Do not restore removed features as such.** AI Core should have what the
   presence layer needs, not the old features as they were.

## Design

4. **Use the references and skills the owner provides.** Read them before
   designing. They are `.claude/skills/frontend-design`, `flow-prototype`,
   `flow-by-flow`, the pinned references in
   `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md`, and the design
   direction in `docs/ai/research/DESIGN_REFERENCES_2026-10-23.md`. Do not
   substitute your own visual defaults for them.
5. **Production UI needs a flow prototype and owner approval first**
   (`flow-prototype`). Prototype, get approval, then build, then remove the
   prototype.
6. **Colour comes from tokens, never literals.** Blue-indigo for presence,
   gold for trading pages.
7. **Colour must not be the only signal.** Every status, direction and alert
   also carries a shape, icon, label or pattern. Colour-vision deficiency
   (protan, deutan, tritan) must be supported. Check it, do not assume it.
8. **Each page is finished, not partly done.** Finishing a page means: its
   colours pass the colour-vision and contrast checks, its navigation works,
   and it sits in its place in the sidebar.

## Navigation and layout

9. **The sidebar and page arrangement are part of the deliverable.** Pages
   are grouped, ordered and reachable from one sidebar. Duplicate or
   superseded pages are removed or redirected, not left beside their
   replacements.
10. **Layout is React layout and React cards.** Use the approved layout
    library (`react-grid-layout`, approved 2026-10-23) and card components.

## How to work

11. **Keep working.** If a decision is needed, recommend an option and take the
    default until the owner picks. Use a question only when it blocks.
12. **Report what is not finished, explicitly.** Do not describe partial work
    as complete. Name the open items.
13. **Leave the local checkout `/home/user/HOPEFX-AI-TRADING` as it is.** Do
    not reset it.
