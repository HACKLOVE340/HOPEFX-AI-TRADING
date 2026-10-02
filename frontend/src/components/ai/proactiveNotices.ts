/**
 * Notices the assistant raises without being asked (Tier 3.2).
 *
 * The server posts one when the account's drawdown crosses the risk manager's
 * own amber early-warning level, or trading halts (`ai/assistant/proactive.py`).
 * It is queued for `GET /api/chat/notices` and pushed live on the private
 * `alerts` WebSocket channel as `{ type: 'ai_notice' }`; `useWebSocket`
 * re-dispatches that as a window event, so any open chat refetches without the
 * socket hook having to know about chat state.
 */
export const AI_NOTICE_EVENT = 'hopefx:ai-notice';

export interface ProactiveNotice {
  id: string;
  at: string;
  source: string;
  level: 'amber' | 'halt' | string;
  title: string;
  text: string;
}

export const NOTICE_SOURCES: Record<string, string> = {
  risk_manager: 'risk manager',
};
