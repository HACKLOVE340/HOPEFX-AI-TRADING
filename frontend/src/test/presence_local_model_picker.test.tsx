/**
 * The admin switch for the presence's local model (owner request 2026-12-16).
 * It offers the fine-tuned assistant and Llama 3, saves through the normal
 * platform-config value, and says which model is answering now, including when
 * the chosen one is not installed on the Ollama server.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import React, { useState } from 'react';

const localModelsMock = vi.fn();
vi.mock('../hooks/useApi', () => ({ superadminApi: { localModels: () => localModelsMock() } }));

import LocalModelPicker from '../pages/settings/LocalModelPicker';

const report = (over: object = {}) => ({
  data: {
    saved: 'hopefx-assistant', source: 'saved', first: 'hopefx-assistant',
    candidates: [
      { position: 1, model: 'hopefx-assistant', installed: false },
      { position: 2, model: 'llama3', installed: true },
    ],
    answering: 'llama3',
    options: [{ model: 'hopefx-assistant', installed: false }, { model: 'llama3', installed: true }],
    server_reachable: true, installed_known: true,
    warnings: ["Ollama does not have 'hopefx-assistant', so 'llama3' answers instead. Install it on the server to use it."],
    assistant_model: 'hopefx-assistant', default_model: 'llama3',
    ...over,
  },
});

function Harness({ initial, onChange }: { initial: string; onChange: (v: string) => void }) {
  const [v, setV] = useState(initial);
  return <LocalModelPicker value={v} onChange={(x) => { setV(x); onChange(x); }} />;
}

describe('presence local model picker', () => {
  beforeEach(() => localModelsMock.mockReset());

  it('offers both models and changes the saved value', async () => {
    localModelsMock.mockResolvedValue(report({ saved: '', first: 'llama3', answering: 'llama3', warnings: [] }));
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<Harness initial="" onChange={onChange} />);
    const select = await screen.findByRole('combobox', { name: /Presence model/i });
    expect(screen.getByRole('option', { name: /HOPEFX assistant/i })).toBeTruthy();
    expect(screen.getByRole('option', { name: /Llama 3 \(default\)/i })).toBeTruthy();
    await user.selectOptions(select, 'hopefx-assistant');
    expect(onChange).toHaveBeenLastCalledWith('hopefx-assistant');
  });

  it('says Llama 3 answers when the chosen model is not installed', async () => {
    localModelsMock.mockResolvedValue(report());
    render(<Harness initial="hopefx-assistant" onChange={vi.fn()} />);
    expect(await screen.findByText(/Answering first now: llama3/i)).toBeTruthy();
    expect(screen.getByText(/does not have 'hopefx-assistant'/i)).toBeTruthy();
  });

  it('shows an error when the report cannot be read, and still offers both models', async () => {
    localModelsMock.mockRejectedValue(new Error('boom'));
    render(<Harness initial="" onChange={vi.fn()} />);
    expect(await screen.findByRole('option', { name: /HOPEFX assistant/i })).toBeTruthy();
    expect(await screen.findByText(/boom|Could not read/i)).toBeTruthy();
  });
});
