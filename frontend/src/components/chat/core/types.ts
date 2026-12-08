/**
 * Shared chat types (Admin assistant plan, section B). Moved from AIChat.tsx;
 * every chat surface renders these.
 */
import type { ChatToolOutcome } from '../../ai/ChatToolResults';

export type { ChatToolOutcome };

/** Which assistant a conversation talks to. Only `user` exists today; the
 *  superadmin assistant arrives with its own backend (plan Phase 4). */
export type ChatProfile = 'user' | 'superadmin';

export interface ChatTurn {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  ts: number;
  /** Thumbnails of what was attached to this user turn. */
  images?: { name: string; preview: string }[];
  /** Who wrote an assistant turn: "provider · model", or "offline". */
  servedBy?: string;
  /** Something the user should know about this answer. */
  notice?: string;
  /** The turn was answered from the platform reference: its content
   *  already carries the offline caveat, so a separate notice would repeat it. */
  offline?: boolean;
  /** True when this turn reports a failure rather than an answer. */
  failed?: boolean;
  /** HTTP status of a refused request, when there was one. */
  failureStatus?: number;
  /** Read-only lookups the assistant made for this answer, rendered under it. */
  tools?: ChatToolOutcome[];
  /** True while token chunks are still arriving. */
  streaming?: boolean;
  /** What the server measured for this answer ("first words 12 s · 1,050 prompt tokens"); absent when it measured nothing. */
  timingText?: string;
  experienceEventId?: string;
  /** The saved message this turn is (server `message_id`), when the server saved it. */
  serverMessageId?: string;
  feedback?: FeedbackLabel;
  feedbackError?: string;
}

export type FeedbackLabel = 'helpful' | 'needs_correction';

export interface ChatReply {
  response?: string;
  provider?: string | null;
  model?: string | null;
  mode?: string;
  notice?: string | null;
  images_seen?: boolean | null;
  tools?: ChatToolOutcome[];
  experience_event_id?: string | null;
}

/** An image ready to send: what the server receives. */
export interface ChatImagePayload {
  media_type: string;
  data_b64: string;
}

/** A card rendered inside the conversation by a later task (lookups, jobs,
 *  controls, proposals, refusals, notices). Declared here so callers share it. */
export interface ChatCard {
  kind: 'lookup' | 'job' | 'control' | 'proposal' | 'refusal' | 'notice';
  id: string;
  data: unknown;
}
