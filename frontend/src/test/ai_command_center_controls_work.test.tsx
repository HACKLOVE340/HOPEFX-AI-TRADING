/**
 * Volume 01: the two dead controls in pages/AIIntelligence.tsx.
 *
 * - "Open command palette" was a button with no onClick.
 * - "Search agents, controls, markets, approvals" was an input with no value
 *   or onChange: it accepted typing and did nothing with it.
 */
import React from 'react';
import { describe, it, expect } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { CommandPalette, openCommandPalette } from '../components/CommandPalette';
import { findWorkspaces } from '../pages/AIIntelligence';

const page = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'pages/AIIntelligence.tsx'), 'utf8');

describe('the command-palette button opens the palette', () => {
  it('openCommandPalette() opens the mounted palette', () => {
    render(<MemoryRouter><CommandPalette /></MemoryRouter>);
    expect(screen.queryByRole('dialog', { name: 'Command palette' })).toBeNull();
    act(() => { openCommandPalette(); });
    expect(screen.getByRole('dialog', { name: 'Command palette' })).toBeTruthy();
  });

  it('the page button calls it', () => {
    expect(page).toMatch(/aria-label="Open command palette"[^>]*onClick=\{openCommandPalette\}|onClick=\{openCommandPalette\}[^>]*aria-label="Open command palette"/);
  });
});

describe('Find control searches the workspaces', () => {
  it('matches workspace names by any word, case-insensitively', () => {
    expect(findWorkspaces('risk')).toContain('Risk & Governance');
    expect(findWorkspaces('BACKTEST')).toContain('Replay & Backtest');
    expect(findWorkspaces('')).toEqual([]);
    expect(findWorkspaces('zzzz')).toEqual([]);
  });

  it('the search input is controlled', () => {
    const input = page.match(/<input aria-label="Search agents, controls, markets, approvals"[^>]*>/)?.[0] ?? '';
    expect(input).toMatch(/value=\{/);
    expect(input).toMatch(/onChange=\{/);
  });
});
