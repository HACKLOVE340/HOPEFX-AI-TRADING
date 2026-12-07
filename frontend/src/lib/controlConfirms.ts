/**
 * Confirmation texts for platform controls that change what every user can do.
 *
 * Owner decision 2026-11-24 (page audit): maintenance mode, lockdown and engine
 * pause get a two-step confirm that names the effect and how to undo it, and so
 * does resuming trading (lifting the kill switch, or resuming from a pause).
 * ACTIVATING the kill switch stays one click, because stopping reduces risk and
 * must never be slowed down; cache flush is unchanged. One table, so the same control reads
 * the same on every page that offers it. Each effect states only what the
 * backend route is documented to do.
 */
import type { ConfirmOptions } from '../components/ConfirmDialog';

export const CONTROL_CONFIRMS = {
  maintenanceOn: {
    title: 'Turn on maintenance mode?',
    description: 'Effect: sets the platform-wide maintenance flag and its message.\nUndo: turn maintenance mode off from this control.',
    confirmLabel: 'Turn on maintenance',
    variant: 'warning',
  },
  maintenanceOff: {
    title: 'Turn off maintenance mode?',
    description: 'Effect: clears the platform-wide maintenance flag.\nUndo: turn maintenance mode back on from this control.',
    confirmLabel: 'Turn off maintenance',
    variant: 'warning',
  },
  lockdownOn: {
    title: 'Enable security lockdown?',
    description: 'Effect: platform-wide lockdown: trading is halted and new sessions are blocked until it is lifted.\nUndo: disable lockdown from this control.',
    confirmLabel: 'Enable lockdown',
    variant: 'danger',
  },
  lockdownOff: {
    title: 'Disable security lockdown?',
    description: 'Effect: lifts the lockdown; trading and new sessions are allowed again.\nUndo: enable lockdown again from this control.',
    confirmLabel: 'Disable lockdown',
    variant: 'warning',
  },
  liftKillSwitch: {
    title: 'Lift the kill switch and resume trading?',
    description: 'Effect: the kill switch is cleared and trading may place orders again.\nUndo: activate the kill switch (one click).',
    confirmLabel: 'Resume trading',
    variant: 'warning',
  },
  resumeFromPause: {
    title: 'Resume the trading engine?',
    description: 'Effect: the order path accepts new orders again.\nUndo: Pause.',
    confirmLabel: 'Resume trading',
    variant: 'warning',
  },
  enginePause: {
    title: 'Pause the trading engine?',
    description: 'Effect: the order path refuses new orders until trading is resumed. Open positions are not closed.\nUndo: Resume trading.',
    confirmLabel: 'Pause trading',
    variant: 'warning',
  },
} satisfies Record<string, ConfirmOptions>;
