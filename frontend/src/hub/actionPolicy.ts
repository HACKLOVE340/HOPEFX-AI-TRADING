/**
 * hub/actionPolicy.ts — how the presence may carry out an action, by tier.
 *
 * The tiers are the server's own (`ai/policy/roles.py`: view, propose,
 * approve, execute). This file only decides how the interface presents an
 * action. It is not an access control: the server enforces role, 2FA and
 * quorum on every call, and a client that skipped this file would still be
 * refused.
 *
 * The rule follows the approval pattern Bops uses for its bots: reading runs
 * at once; anything that changes state asks the person first; anything that
 * commits money or deploys a model needs more than one approver.
 */

export const ACTION_TIERS = ['view', 'propose', 'approve', 'execute'] as const;
export type ActionTier = (typeof ACTION_TIERS)[number];

export type ActionGate =
  /** Runs at once. Reading changes nothing. */
  | { kind: 'run' }
  /** Waits for an explicit "Do it". The person sees what will happen first. */
  | { kind: 'confirm'; reason: string }
  /** Needs a quorum of approvers, and may need a Super Admin and 2FA. */
  | { kind: 'quorum'; reason: string; needsSuperadmin: boolean; needs2fa: boolean }
  /** Unknown tier. Refused, because a tier nobody classified is not safe to guess. */
  | { kind: 'denied'; reason: string };

export function gateFor(tier: string): ActionGate {
  switch (tier) {
    case 'view':
      return { kind: 'run' };
    case 'propose':
      return { kind: 'confirm', reason: 'Creates a proposal. Nothing changes until it is approved.' };
    case 'approve':
      return { kind: 'confirm', reason: 'Records your approval on a pending proposal.' };
    case 'execute':
      return {
        kind: 'quorum',
        reason: 'Changes live state. Needs an approving quorum, a Super Admin and two-factor sign-in.',
        needsSuperadmin: true,
        needs2fa: true,
      };
    default:
      return { kind: 'denied', reason: `Unknown action tier "${tier}". Refused until it is classified.` };
  }
}

/** True when the action may run with no further question. Only reading does. */
export function runsAtOnce(tier: string): boolean {
  return gateFor(tier).kind === 'run';
}
