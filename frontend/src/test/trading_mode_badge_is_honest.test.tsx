/**
 * Volume 01, V1-12 (owner decision 2026-11-23): the trading-mode badge says
 * UNKNOWN when the mode cannot be read, and LIVE is the alarm.
 *
 * Before: any failure of /api/health/live rendered nothing, so "mode unknown"
 * looked like "no indicator", and LIVE was drawn in gain-green while PAPER was
 * warning-amber — the risk signal upside down.
 */
import React from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';

import { TradingModeBadge } from '../components/sidebar/Sidebar';

function answer(body: unknown, ok = true) {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok, json: async () => body })));
}

afterEach(() => { vi.unstubAllGlobals(); });

describe('TradingModeBadge', () => {
  it('says UNKNOWN when the health endpoint fails', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('offline'); }));
    render(<TradingModeBadge collapsed={false} />);
    expect(await screen.findByText('UNKNOWN')).toBeTruthy();
  });

  it('says UNKNOWN on a non-OK answer or a mode it does not recognise', async () => {
    answer({}, false);
    const { unmount } = render(<TradingModeBadge collapsed={false} />);
    expect(await screen.findByText('UNKNOWN')).toBeTruthy();
    unmount();
    answer({ trading_mode: 'sandbox' });
    render(<TradingModeBadge collapsed={false} />);
    expect(await screen.findByText('UNKNOWN')).toBeTruthy();
  });

  it('draws LIVE in the loss (alarm) colour and PAPER calmly', async () => {
    answer({ trading_mode: 'live' });
    const { unmount } = render(<TradingModeBadge collapsed={false} />);
    const live = await screen.findByText('LIVE');
    expect(live.closest('[data-mode]')?.getAttribute('style')).toMatch(/var\(--loss\)/);
    unmount();
    answer({ trading_mode: 'paper' });
    render(<TradingModeBadge collapsed={false} />);
    const paper = await screen.findByText('PAPER');
    const style = paper.closest('[data-mode]')?.getAttribute('style') ?? '';
    expect(style).not.toMatch(/var\(--loss\)|var\(--gain\)/);
  });

  it('names the mode for screen readers when collapsed to a dot', async () => {
    answer({ trading_mode: 'live' });
    render(<TradingModeBadge collapsed />);
    expect(await screen.findByRole('status', { name: /trading mode: live/i })).toBeTruthy();
  });
});
