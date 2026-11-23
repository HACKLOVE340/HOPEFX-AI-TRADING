/**
 * Admin assistant plan, Task 1.3: the capability-by-source checklist as tests.
 *
 * Each row names a capability one of the old chat surfaces had, and the test
 * proves it survived on the shared core (components/chat/core, through
 * AIChat). A row whose capability belongs to a later task is `it.todo` with
 * that task named, so nothing red sits on the branch unmarked.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';

const api = vi.hoisted(() => ({
  send: vi.fn(async () => ({ data: { response: 'Gold is up.', mode: 'model', provider: 'p', model: 'm', experience_event_id: 'evt-1' } })),
  clearHistory: vi.fn(async () => ({})),
  notices: vi.fn(async () => ({ data: { notices: [] } })),
  noticesSeen: vi.fn(async () => ({})),
  feedback: vi.fn(async () => ({})),
}));
vi.mock('../hooks/useApi', () => ({ aiAssistantApi: api }));

const voiceState = vi.hoisted(() => ({ sttMode: 'browser' as 'browser' | 'cloud' }));
vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    sttSupported: true, ttsSupported: false, listening: false, transcript: '', transcribing: false,
    sttMode: voiceState.sttMode, error: null,
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
  }),
}));
vi.mock('../hub/presenceSummons', () => ({ summonPresence: vi.fn(), dismissPresence: vi.fn() }));

import AIChat from '../components/ai/AIChat';

Element.prototype.scrollIntoView = vi.fn();

async function askOnce(session: string) {
  render(<AIChat sessionId={session} />);
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'gold?' } });
  fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
  await screen.findByText('Gold is up.');
}

describe('chat core capability checklist', () => {
  beforeEach(() => {
    api.feedback.mockClear();
    api.send.mockClear();
    voiceState.sttMode = 'browser';
  });

  // Row 1 (drop). Attach and paste are pinned by ai_chat_attaches_images_and_names_its_model.
  it('row 1: an image dropped on the conversation is attached', async () => {
    const { container } = render(<AIChat sessionId="row1" />);
    const png = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])], 'drop.png', { type: 'image/png' });
    const root = container.firstElementChild as HTMLElement;
    fireEvent.drop(root, { dataTransfer: { files: [png], items: [], types: ['Files'] } });
    // Either a preview appears, or the browser-side check refuses it with a
    // reason; both prove the drop reached the attachment path.
    await waitFor(() => {
      const preview = screen.queryByLabelText('Attached images');
      const refused = screen.queryByRole('alert');
      expect(preview ?? refused).toBeTruthy();
    });
  });

  it('row 2: feedback posts the event id and focus lands on the recorded line', async () => {
    await askOnce('row2');
    fireEvent.click(screen.getByRole('button', { name: 'This answer was helpful' }));
    const recorded = await screen.findByText(/Feedback recorded: helpful/);
    expect(api.feedback).toHaveBeenCalledWith('evt-1', 'helpful');
    await waitFor(() => expect(document.activeElement).toBe(recorded));
  });

  it('row 7: in cloud mode the mic is named for cloud transcription and points at the disclosure', () => {
    voiceState.sttMode = 'cloud';
    render(<AIChat sessionId="row7" />);
    const mic = screen.getByRole('button', { name: 'Record a message for cloud transcription' });
    const id = mic.getAttribute('aria-describedby');
    expect(id).toBe('voice-cloud-disclosure');
    expect(document.getElementById(id!)?.textContent).toMatch(/speech-to-text provider/);
  });

  it.todo('row 5: /clear asks for confirmation before anything is deleted (owner: slash commands, Phase 2)');
  it.todo('row 9: widget park/restore survives a remount and Escape focuses the launcher (owner: Task 1.4, support_widget_on_core)');
  it.todo('row 11: Workbench follow-up sends generation_id and shows slots from max_concurrent (owner: Task 1.4, workbench_followup_on_core)');
  it.todo('row 12: Presence speaks through useChatStream (owner: Task 1.5)');
  it.todo('rows 13-14: superadmin lookups and control cards (owner: Tasks 4.2, 4.3, 6.3)');
  it.todo('rows 16-18: admin panels drawer, conversation sidebar, community rooms (owner: Tasks 2.4, 3.5, 8.1)');
  it.todo('row 19: model-route picker absent until owner decision OD-6');
  it.todo('row 20: no Agent Mode control (owner: unified_chat_page removal)');
});
