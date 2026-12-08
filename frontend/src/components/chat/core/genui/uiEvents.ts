/**
 * The content-free audit of card interactions (POST /api/chat/ui-events,
 * ai/generative_ui/events.py). Only enumerated values and ids are sent: never
 * a figure, a symbol, a filter string or anything typed. Fire and forget: an
 * audit that cannot be written never blocks what the person did.
 */
import { aiAssistantApi } from '../../../../hooks/useApi';
import type { UIDescriptor } from './descriptor';

export type UIEventKind =
  | 'open_drilldown' | 'rerun_tool' | 'open_fullscreen' | 'close_fullscreen' | 'open_floating'
  | 'pin_to_workspace' | 'unpin' | 'copy_values' | 'change_symbol' | 'change_timeframe'
  | 'sort_column' | 'filter_rows';

export interface UIEventRef {
  conversationId?: string;
  messageId?: string;
  pinId?: string;
}

const ID = /^[A-Za-z0-9_-]{1,40}$/;

/** The lookup's short name ("assistant.risk_status" → "risk_status"). */
export function toolOf(card: UIDescriptor): string | undefined {
  const raw = card.provenance?.tool;
  return raw ? raw.split('.').pop() : undefined;
}

export function reportUIEvent(event: UIEventKind, card: UIDescriptor, ref: UIEventRef = {}): void {
  const body: Record<string, string> = { event, component: card.component };
  const tool = toolOf(card);
  if (tool) body.tool = tool;
  if (ref.conversationId && ID.test(ref.conversationId)) body.conversation_id = ref.conversationId;
  if (ref.messageId && ID.test(ref.messageId)) body.message_id = ref.messageId;
  if (ref.pinId && ID.test(ref.pinId)) body.pin_id = ref.pinId;
  try {
    void Promise.resolve(aiAssistantApi.uiEvent(body)).catch(() => undefined);
  } catch {
    /* the audit never blocks the action */
  }
}
