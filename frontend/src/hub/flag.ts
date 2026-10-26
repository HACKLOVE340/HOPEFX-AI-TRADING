/**
 * hub/flag.ts — the AI Hub presence flag, `VITE_HUB_ENABLED`.
 *
 * Decision D2 (AI Hub, revised): AI Hub is the platform coordinator and primary
 * interface, hosted on the existing AI Core route. AI Core remains the backend
 * capability/model/evidence service, and its page remains its operator-facing
 * observability surface.
 *
 * Owner decision 6 (2026-10-26): keep the flag and make it a real gate. It
 * controls the AI Hub entry in the sidebar column (see `visibleHubs` in
 * components/sidebar/navConfig.ts). It does NOT control the startup view: AI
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
