/**
 * engineHalts.ts — the engine banner's state, derived from GET /superadmin/engine/status.
 *
 * Two different controls stop new orders: the administrator pause (the
 * trading_paused gate; reversible; closes nothing) and the kill switch (the
 * emergency stop). `running` comes from the engine loop and stays true through
 * both, so it cannot decide the banner on its own. The kill switch is read from
 * the status payload, which reports the live switch, not the persisted config.
 */

export type EngineBannerState = 'halted' | 'paused' | 'running' | 'standby' | 'stopped' | 'unknown';
export type EngineBannerTone = 'loss' | 'warn' | 'gain' | 'neutral';

export interface EngineStatusRead {
  running?: boolean;
  status?: string;
  // null: the server could not read the switch (platform.py _live_kill_switch_active)
  kill_switch_active?: boolean | null;
}

export interface EngineBanner {
  state: EngineBannerState;
  label: string;
  tone: EngineBannerTone;
  reason: string;
}

export function engineBannerState(s: EngineStatusRead | null | undefined): EngineBanner {
  if (!s) {
    return { state: 'unknown', label: 'UNKNOWN', tone: 'neutral', reason: 'Engine status was not read.' };
  }
  if (s.kill_switch_active === null) {
    return { state: 'unknown', label: 'KILL SWITCH UNKNOWN', tone: 'warn',
      reason: 'The kill switch could not be read; do not assume trading is allowed.' };
  }
  if (s.kill_switch_active === true) {
    return { state: 'halted', label: 'HALTED', tone: 'loss',
      reason: 'Kill switch active: the emergency stop is holding all trading.' };
  }
  const status = s.status ?? (s.running ? 'running' : 'stopped');
  if (status === 'paused') {
    return { state: 'paused', label: 'PAUSED', tone: 'warn',
      reason: 'Administrator pause: no new orders; nothing is closed. Not the kill switch.' };
  }
  if (status === 'standby') {
    return { state: 'standby', label: 'STANDBY', tone: 'warn', reason: 'Engine created but not started.' };
  }
  if (status === 'stopped' || s.running === false) {
    return { state: 'stopped', label: status.toUpperCase(), tone: 'loss', reason: 'Engine loop is not running.' };
  }
  return { state: 'running', label: 'RUNNING', tone: 'gain', reason: '' };
}
