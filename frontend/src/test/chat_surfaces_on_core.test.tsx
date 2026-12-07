/**
 * Admin assistant plan, Task 1.4: the support widget, Ask AI and the Workbench
 * run on the shared chat core (rows 9, 10 and 11 of the 1.3 checklist).
 *
 * They already rendered <AIChat>; since 2026-11-23 AIChat is the wrapper over
 * components/chat/core, so these tests confirm the wiring and the two
 * behaviours the checklist names that no earlier test pinned. Since 2026-12-07
 * rows 9 and 10 no longer hold a conversation: they open the one assistant
 * page for the role, so that each role has one conversation and one history.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const api = vi.hoisted(() => ({
  send: vi.fn(async () => ({ data: { response: 'Follow-up answered.', mode: 'model', provider: 'p', model: 'm' } })),
  clearHistory: vi.fn(async () => ({})),
  notices: vi.fn(async () => ({ data: { notices: [] } })),
  noticesSeen: vi.fn(async () => ({})),
  feedback: vi.fn(async () => ({})),
}));
vi.mock('../hooks/useApi', () => ({ aiAssistantApi: api }));
vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    sttSupported: false, ttsSupported: false, listening: false, transcript: '',
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
  }),
}));
vi.mock('../hub/presenceSummons', () => ({ summonPresence: vi.fn(), dismissPresence: vi.fn() }));

import AIChat from '../components/ai/AIChat';
import AISupportWidget, { OPEN_ASSISTANT_EVENT } from '../components/ai/AISupportWidget';

Element.prototype.scrollIntoView = vi.fn();

const src = (rel: string) => readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', rel), 'utf8');

describe('every chat surface renders the shared core', () => {
  it('AIChat is built on components/chat/core', () => {
    const chat = src('components/ai/AIChat.tsx');
    expect(chat).toMatch(/from '\.\.\/chat\/core\/useChatStream'/);
    expect(chat).toMatch(/from '\.\.\/chat\/core\/ChatMessageList'/);
    expect(chat).toMatch(/from '\.\.\/chat\/core\/ChatComposer'/);
    expect(chat).not.toMatch(/aiAssistantApi\.(send|stream)\(/);
  });

  it('row 11, Workbench renders <AIChat> and calls no chat API of its own', () => {
    const file = src('components/ai/GenerationWorkbench.tsx');
    expect(file).toMatch(/<AIChat\b/);
    expect(file).not.toMatch(/aiAssistantApi\.(send|stream)\(/);
  });

  // Rows 9 and 10 were merged into the one assistant page per role
  // (2026-12-07, standard §chat): the widget is a launcher and Ask AI a link.
  it.each([
    ['row 9, support widget', 'components/ai/AISupportWidget.tsx', /OPEN_ASSISTANT_EVENT/],
    ['row 10, Ask AI', 'pages/AIIntelligence.tsx', /to="\/assistant"/],
  ])('%s opens the assistant page instead of holding a conversation', (_row, rel, opens) => {
    const file = src(rel);
    expect(file).not.toMatch(/<AIChat\b/);
    expect(file).not.toMatch(/aiAssistantApi\.(send|stream)\(/);
    expect(file).toMatch(opens);
  });
});

describe('row 9: the support widget', () => {
  beforeEach(() => {
    localStorage.clear();
    Element.prototype.setPointerCapture = vi.fn();
    Element.prototype.releasePointerCapture = vi.fn();
    Element.prototype.hasPointerCapture = vi.fn(() => false);
    window.innerWidth = 1280;
    window.innerHeight = 900;
  });

  it('a click asks the shell to open the assistant and opens no panel of its own', () => {
    const heard = vi.fn();
    window.addEventListener(OPEN_ASSISTANT_EVENT, heard);
    render(<AISupportWidget />);
    const launcher = screen.getByRole('button', { name: /open the assistant/i });
    act(() => {
      launcher.dispatchEvent(new PointerEvent('pointerdown', { pointerId: 1, bubbles: true, clientX: 1240, clientY: 860 }));
      launcher.dispatchEvent(new PointerEvent('pointerup', { pointerId: 1, bubbles: true, clientX: 1240, clientY: 860 }));
    });
    window.removeEventListener(OPEN_ASSISTANT_EVENT, heard);
    expect(heard).toHaveBeenCalledTimes(1);
    expect(screen.queryByLabelText('Message')).toBeNull();
  });
});

describe('row 11: a Workbench follow-up', () => {
  it('sends its generation id with the message', async () => {
    api.send.mockClear();
    render(<AIChat sessionId="job-7" generationId="gen-7" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'why?' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    await screen.findByText('Follow-up answered.');
    const args = api.send.mock.calls[0] as unknown[];
    expect(args[1]).toBe('job-7');
    expect(args[3]).toBe('gen-7');
  });
});
