/**
 * hub/flag.ts — whether the existing AI Core route opens on the Hub presence.
 *
 * Decision D2, revised: AI Hub is the platform coordinator and primary
 * interface, hosted here on the existing AI Core route for this rollout, and
 * open to the Super Admin alone (AI_HUB_DECISIONS D5). Every
 * tab that page already has —
 * Workbench, Overview, Model chain, Spend, Calls, Governance — stays exactly
 * where it was; what changes is which one you see first.
 *
 * This preserves the Hub's primary-interface role without deleting anything or
 * creating a second AI screen beside the existing AI surfaces. AI Core remains
 * the backend capability/model/evidence service and its page remains its
 * operator-facing observability surface.
 *
 * Still behind a flag, per §30-I. Changing what a page opens on is a change to
 * what every operator sees first, and the status board must stay one variable
 * away for the life of the rollout.
 *
 * **Off unless the value is exactly `true`.** Not truthy, not "yes", not
 * "TRUE " with a trailing space: a typo in a deployment variable must fail
 * toward the behaviour that already works.
 */

export function hubEnabled(): boolean {
  return (import.meta.env.VITE_HUB_ENABLED as string | undefined) === 'true';
}
