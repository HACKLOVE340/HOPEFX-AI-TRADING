# Design references: register and pins

**Date:** 23 October 2026. **Status:** register. Every entry below says whether it was inspected, and at which pin. Read `docs/ai/OWNER_DIRECTIVES.md` first. It sets the rules these references serve.

## Use order

1. Owner directives (`docs/ai/OWNER_DIRECTIVES.md`).
2. Repo design skills: `.claude/skills/frontend-design/SKILL.md` (visual direction), `.claude/skills/flow-prototype/SKILL.md` (prototype before production UI, owner approval), `.claude/skills/flow-by-flow/` (the build process, with `references/`).
3. Pinned external references, below. Patterns only. No code is copied without a licence check.
4. Builder judgment last.

## Register

| Reference | Role here | Licence | Pin | Inspection |
|---|---|---|---|---|
| `frontend-design` skill (repo) | Visual direction, type, restraint | Repo skill | in repo | Read in full on 2026-10-23 |
| `flow-prototype` skill (repo) | Prototype a whole flow before production UI | Repo skill | in repo | Read on 2026-10-23 |
| `flow-by-flow` skill (repo) | Build process and verification | Repo skill | in repo | Read on 2026-10-23 |
| APEX-UI (`RubenM1990/APEX-UI`) | Spatial command-centre and presence pattern: a hybrid of SVG chrome with a small 3D core | MIT | `a8732fad1078a809cadfa810cb0d89cf4445dbed` (2026-09-11) | **Inspected at this pin.** See below |
| Three.js (`three`, `@types/three`) | 3D scene runtime, already used by the presence layer | MIT | exact version pinned in `frontend/package.json` | In use |
| `react-grid-layout` | Widget workspace layout | MIT | exact version pinned in `frontend/package.json` | Approved by the owner (2026-10-23, "Approve as-is") |
| `lightweight-charts` skill (repo) | Charts | Repo skill | in repo | Present |

## APEX-UI: what was inspected, and what is taken

Inspected by fetching the registered commit and reading the licence, the README and the component list. Source files were not copied.

- **Structure.** The orb ring, the reasoning graph and the status bar are hand-written SVG and CSS. The cyan particle core is a small `react-three-fiber` scene. Panels are React components.
- **Motion.** The 3D core is skipped under `prefers-reduced-motion`.
- **Accessibility.** The decorative SVG graph is mirrored by a real, keyboard-navigable list (`.visually-hidden`). Every control is focusable.
- **Attribution.** Its CREDITS file names 21st.dev MIT components for the shader backdrop and the overview panel. Those components were **not** inspected and are **not** to be used. Each would need its own licence check.

**Taken as a pattern:** 2D chrome in SVG and CSS, a small 3D focal element, reduced-motion fallback, and a keyboard-accessible text mirror of every visual graph. The text mirror is required for the colour and screen-reader rules in `OWNER_DIRECTIVES.md`.

## Rules derived from these references

- **2D and 3D surfaces are built from tokens.** No colour literals (the colour ratchet counts them). Presence uses blue-indigo; trading pages use gold.
- **Every visual graph has a text or list equivalent**, and every status has a non-colour signal (icon, label, or shape).
- **3D is a focal element, not the layout.** Layout and information come from React layout and React cards. The 3D element sits inside a card and can be turned off.
- **Reduced motion** disables animation and any 3D loop, with a static fallback.

## Still open

1. **Colour-vision and contrast audit of every page.** Not done. The existing `meaning_survives_without_colour` test covers only some surfaces.
2. **Sidebar and page arrangement.** Not finished. `navConfig.ts` still holds the flat list and the superseded AI pages.
3. **Moving the AI pages into AI Core.** Not finished. The Hub is removed from AI Core and the `ai` hub redirects to it, but the AI Chart, AI Strategy and AI Assistant pages still sit outside it.
4. **3D depth for the AI Core.** Not designed. It needs a `flow-prototype` run and owner approval first.
