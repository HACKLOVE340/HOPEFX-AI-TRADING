/**
 * Chat-scoped tokens (owner decision 2026-11-23).
 *
 * Champagne brass is the accent of the chat and community surfaces ONLY.
 * The global --accent must not move, because every other page reads it. The
 * user's own bubble is neutral; red is kept for loss, danger and failure.
 * The owner's exact values are pinned by tests/unit/test_chat_accent_is_scoped.py.
 *
 * Read from the source: a token that is declared in one theme only, or a
 * global accent that quietly changed, is exactly what this catches.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const CSS = readFileSync(resolve(__dirname, '../index.css'), 'utf8');

/** The declarations of the first block whose selector text starts at `head`. */
function block(head: string): Map<string, string> {
  const at = CSS.indexOf(head);
  if (at < 0) throw new Error(`block not found: ${head}`);
  const open = CSS.indexOf('{', at);
  let depth = 0;
  let end = open;
  for (let i = open; i < CSS.length; i++) {
    if (CSS[i] === '{') depth++;
    else if (CSS[i] === '}') {
      depth--;
      if (depth === 0) {
        end = i;
        break;
      }
    }
  }
  const body = CSS.slice(open + 1, end).replace(/\/\*[\s\S]*?\*\//g, '');
  const out = new Map<string, string>();
  for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out.set(m[1]!, m[2]!.trim());
  return out;
}

const dark = block(':root,\n  [data-theme="dark"]');
const light = block(':root[data-theme="light"] {');
const ai = block('[data-surface="ai"] {');
const aiLight = block(':root[data-theme="light"] [data-surface="ai"]');

const CHAT_TOKENS = [
  '--chat-accent',
  '--chat-accent-ink',
  '--chat-accent-soft',
  '--chat-focus',
  '--chat-bubble-user',
  '--chat-bubble-user-ink',
  '--chat-bubble-ai',
  '--chat-bubble-ai-edge',
  '--chat-code-bg',
  '--chat-meta',
];

function lum(hex: string): number {
  const h = hex.slice(1);
  const c = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const [r, g, b] = c.map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}
function contrast(a: string, b: string): number {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x! + 0.05) / (y! + 0.05);
}

describe('chat accent is scoped to chat surfaces', () => {
  it('keeps the chat accent apart from the global accent', () => {
    // Exact owner values (and the unchanged global accent) are pinned in
    // tests/unit/test_chat_accent_is_scoped.py, so this file carries no literal.
    expect(dark.get('--chat-accent')).not.toBe(dark.get('--accent'));
    expect(light.get('--chat-accent')).not.toBe(light.get('--accent'));
    expect(ai.get('--chat-accent')).toBe(dark.get('--chat-accent'));
    expect(ai.get('--chat-accent-ink')).toBe(dark.get('--chat-accent-ink'));
  });

  it('declares every chat token in both themes, on the AI surface, and in its light override', () => {
    for (const t of CHAT_TOKENS) {
      expect(dark.has(t), `${t} missing in dark`).toBe(true);
      expect(light.has(t), `${t} missing in light`).toBe(true);
      expect(ai.has(t), `${t} missing on [data-surface="ai"]`).toBe(true);
      expect(aiLight.get(t), `${t} must inherit under the light AI override`).toBe('inherit');
    }
  });

  it('never points a chat bubble at the loss colour', () => {
    for (const m of [dark, light, ai]) {
      for (const t of ['--chat-bubble-user', '--chat-bubble-ai']) expect(m.get(t)).not.toMatch(/--loss/);
    }
  });

  it('clears WCAG contrast for the accent and its ink in both themes', () => {
    for (const [name, m] of [
      ['dark', dark],
      ['light', light],
    ] as const) {
      const accent = m.get('--chat-accent')!;
      expect(contrast(accent, m.get('--bg')!), `${name}: accent on bg`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(accent, m.get('--surface')!), `${name}: accent on surface`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(m.get('--chat-accent-ink')!, accent), `${name}: send ink on accent`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(m.get('--chat-focus')!, m.get('--bg')!), `${name}: focus ring`).toBeGreaterThanOrEqual(3);
      expect(contrast(m.get('--text')!, m.get('--chat-bubble-user')!), `${name}: text on user bubble`).toBeGreaterThanOrEqual(4.5);
    }
  });
});
