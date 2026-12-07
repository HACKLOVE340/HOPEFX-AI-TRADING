/**
 * What a slow local model costs, in words a person can read.
 *
 * The server measures it (`api/chat.py::_turn_timing`) and sends it on the
 * stream's `done` frame as `timing`; a `status` frame with `state: "waiting"`
 * arrives every few seconds while the model is still reading the prompt. Nothing
 * here is estimated in the browser: a field the server did not measure is
 * absent, and absent is not printed as zero.
 */
export interface TurnTiming {
  first_token_ms?: number | null;
  total_ms?: number | null;
  prompt_tokens?: number | null;
  tokens_out?: number | null;
  gateway_first_chunk_ms?: number | null;
  leg?: { provider?: string | null; model?: string | null } | null;
  profile?: string | null;
}

function seconds(ms: number): string {
  return ms >= 10_000 ? `${Math.round(ms / 1000)} s` : `${(ms / 1000).toFixed(1)} s`;
}

/** "first words 12 s · 1,050 prompt tokens · local prompt", or undefined when nothing was measured. */
export function describeTiming(timing?: TurnTiming | null): string | undefined {
  if (!timing) return undefined;
  const parts: string[] = [];
  if (typeof timing.first_token_ms === 'number') parts.push(`first words ${seconds(timing.first_token_ms)}`);
  if (typeof timing.prompt_tokens === 'number' && timing.prompt_tokens > 0) {
    parts.push(`${timing.prompt_tokens.toLocaleString('en-US')} prompt tokens`);
  }
  if (timing.profile === 'local') parts.push('compact prompt for a local model');
  return parts.length ? parts.join(' · ') : undefined;
}

/** The line shown in place of "Thinking" while the model has not produced a word. */
export function waitingText(elapsedS?: number | null): string {
  if (typeof elapsedS !== 'number' || elapsedS < 1) return 'Thinking…';
  return `Still reading your question… ${Math.round(elapsedS)} s. A model on a slow CPU can take a minute before its first word.`;
}
