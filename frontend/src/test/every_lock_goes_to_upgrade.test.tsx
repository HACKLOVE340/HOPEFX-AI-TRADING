/**
 * Volume 01, V1-06 (owner decision 2026-11-23): every lock goes to the one
 * in-app upgrade page, /upgrade.
 *
 * Locked sidebar rows went to /upgrade, but the hub's "plans" link, the
 * SubscriptionGate's "Upgrade now" and the trial banner went to the public
 * /pricing page (outside the shell), and a locked hub card opened the page
 * itself only to land on the gate wall.
 */
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

vi.mock('../hub/chatContext', () => ({ hubChatContext: () => ({}) }));

import Hub from '../pages/Hub';
import { useStore } from '../store';

const src = (rel: string) => readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', rel), 'utf8');

const Where: React.FC = () => <div data-testid="where">{useLocation().pathname}</div>;

describe('one upgrade destination', () => {
  it('a free member on /analytics: locked cards and the plans link go to /upgrade', () => {
    useStore.setState({ user: { id: 'u', username: 'f', role: 'user', plan: 'free' } as never });
    render(
      <MemoryRouter initialEntries={['/analytics']}>
        <Routes>
          <Route path="/analytics" element={<Hub />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );
    const locked = screen.getByText('On a higher plan').closest('section') as HTMLElement;
    const links = within(locked).getAllByRole('link');
    expect(links.length).toBeGreaterThan(1);
    for (const a of links.filter((l) => !/documentation/i.test(l.textContent ?? ''))) {
      expect(a.getAttribute('href'), a.textContent ?? '').toBe('/upgrade');
    }
    fireEvent.click(links[0]!);
    expect(screen.getByTestId('where').textContent).toBe('/upgrade');
  });

  it.each([
    'components/SubscriptionGate.tsx',
    'components/TrialBanner.tsx',
    'pages/Hub.tsx',
  ])('%s sends no one to the public /pricing page', (rel) => {
    expect(src(rel)).not.toMatch(/['"]\/pricing['"]/);
  });
});
