/** Keep display-only context sanitization equivalent while avoiding literal C0 regexes. */
import { describe, expect, it } from 'vitest';
import { hubChatContext } from '../hub/chatContext';
import type { PageContext } from '../hub/pageContext';

const page = (label: string): PageContext => ({
  label, path: '/trade', area: 'Trading', known: true, inspected: true,
  landmarks: [], problems: [], reason: '',
});

describe('Hub chat context sanitization', () => {
  it('replaces exactly C0 and DEL characters with spaces, preserving every other UTF-16 code unit', () => {
    // All values are data, not regex syntax. Sandwiching prevents trim from
    // hiding an accidental deletion or whitespace coercion.
    for (let code = 0; code <= 0xffff; code++) {
      const char = String.fromCharCode(code);
      const expected = code <= 31 || code === 127 ? 'x x' : `x${char}x`;
      const actual = hubChatContext(page(`x${char}x`)).page?.label;
      if (actual !== expected) throw new Error(`sanitization changed code unit ${code}`);
    }
  });

  it('keeps Unicode text, trim and length bounds', () => {
    expect(hubChatContext(page('  Gold 🟡 é  ')).page?.label).toBe('Gold 🟡 é');
    expect(hubChatContext(page('x'.repeat(500))).page?.label).toHaveLength(160);
  });
});
