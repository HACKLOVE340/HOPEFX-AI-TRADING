/**
 * hub/flag.ts — the AI Hub presence flag, `VITE_HUB_ENABLED`.
 *
 * Decision D2 (AI Hub, revised): AI Hub is the platform coordinator and primary
 * interface, hosted on the existing AI Core route. AI Core remains the backend
 * capability/model/evidence service, and its page remains its operator-facing
 * observability surface.
 *
 * Owner decision 6 (2026-10-26) made it gate the AI Hub entry in the sidebar
 * column. That entry was a hub row; AI Core was also listed in the Operations
 * hub whatever the flag said. Since 2026-12-07 there are no hubs (one sidebar
 * entry is one page), so AI Core is a plain Super Admin row and the flag no
 * longer changes the sidebar — hiding the row would have made AI Core
 * unreachable by clicking. Recorded in
 * docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md (decision N4); the flag is kept
 * for the presence work that reads it. It does NOT control the startup view: AI
 * Core still opens on Presence for the Super Admin whatever this value is, as
 * decision D2 records, and `ai_core_opens_on_presence.test.tsx` pins that.
 * Non-Super-Admin users never see the tab.
 *
 * Off unless the value is exactly `true`, so a typo fails toward the default.
 * Vite fixes the value at build time, so a change needs a rebuild.
 */

export function hubEnabled(): boolean {
  return (import.meta.env.VITE_HUB_ENABLED as string | undefined) === 'true';
}
