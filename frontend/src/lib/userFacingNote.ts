/**
 * Backend notes written for an operator, made safe to show a trader.
 *
 * Audit T-05 (2026-12-07): /dashboard showed "No evaluation data found. Run:
 * python ml/train_with_macro.py --years 8" to every user. A note that tells
 * the reader to run a command is an operator instruction; the user sees what
 * it means instead.
 */
const OPERATOR_INSTRUCTION = /\b(run|execute)\s*:|\bpython3?\s+\S+\.py\b|\b(pip|npm|bash|sh)\s+\S/i;

export function userFacingNote(note: string | null | undefined, fallback: string): string {
  const text = (note ?? '').trim();
  if (!text) return fallback;
  if (OPERATOR_INSTRUCTION.test(text)) return fallback;
  return text;
}
