/**
 * hub/flag.ts — the AI Hub presence flag. **No page reads it.**
 *
 * Decision D2 (AI Hub, revised): AI Hub is the platform coordinator and primary
 * interface, hosted on the existing AI Core route. AI Core remains the backend
 * capability/model/evidence service, and its page remains its operator-facing
 * observability surface.
 *
 * The AI Core route opens on the Presence tab for the Super Admin whatever this
 * value is. `ai_core_opens_on_presence.test.tsx` pins that ("regardless of the
 * deployment feature flag"). Non-Super-Admin users never see the tab. Nothing
 * outside this file calls `hubEnabled()`, so setting `VITE_HUB_ENABLED` changes
 * nothing in the running app.
 *
 * This comment used to say the flag keeps the status board one variable away.
 * That was false. Owner decision (see docs/ai/OWNER_DECISIONS_2026-10-25.md):
 * either gate the presence on this flag, which would change what the Super
 * Admin sees first, or retire the flag and its env variables. Recommended: retire
 * it, because the presence is the decided startup view and a flag nothing reads
 * only misleads the next person who sets it.
 *
 * Until that decision, the value is read only by its own test, so the test
 * documents the current behaviour instead of a planned one.
 *
 * **Off unless the value is exactly `true`.** Not truthy, not "yes", not
 * "TRUE " with a trailing space: a typo must fail toward the behaviour that
 * already works.
 */

export function hubEnabled(): boolean {
  return (import.meta.env.VITE_HUB_ENABLED as string | undefined) === 'true';
}
