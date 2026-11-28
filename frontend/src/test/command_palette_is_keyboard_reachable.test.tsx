/**
 * Volume 01, V1-11 (command palette part).
 *
 * - The launcher was a <div onClick>: not focusable, not a button, so a
 *   keyboard user could open the palette only by knowing Ctrl/Cmd+K.
 * - Result rows were plain <div>s with no listbox/option roles and the input
 *   carried no aria-activedescendant, so arrow-key selection was invisible to
 *   a screen reader.
 */
import React from 'react';
import { describe, it, expect } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { CommandPalette, openCommandPalette } from '../components/CommandPalette';

function mount() {
  return render(<MemoryRouter><CommandPalette /></MemoryRouter>);
}

describe('command palette keyboard access', () => {
  it('the launcher is a button that opens the palette', () => {
    mount();
    const launcher = screen.getByRole('button', { name: /open command palette/i });
    fireEvent.click(launcher);
    expect(screen.getByRole('dialog', { name: 'Command palette' })).toBeTruthy();
  });

  it('results are a listbox of options and the input points at the selected one', () => {
    mount();
    act(() => { openCommandPalette(); });
    const input = screen.getByRole('combobox', { name: /search pages, actions, settings/i });
    const listbox = screen.getByRole('listbox');
    expect(input.getAttribute('aria-controls')).toBe(listbox.id);
    const options = screen.getAllByRole('option');
    expect(options.length).toBeGreaterThan(1);
    expect(options[0]!.getAttribute('aria-selected')).toBe('true');
    expect(input.getAttribute('aria-activedescendant')).toBe(options[0]!.id);
    fireEvent.keyDown(input, { key: 'ArrowDown' });
    const after = screen.getAllByRole('option');
    expect(after[1]!.getAttribute('aria-selected')).toBe('true');
    expect(input.getAttribute('aria-activedescendant')).toBe(after[1]!.id);
  });
});
