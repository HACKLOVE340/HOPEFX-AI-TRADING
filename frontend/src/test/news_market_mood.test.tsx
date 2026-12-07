/**
 * Owner decision 2026-11-30: the financial-sentiment model is SHOWN only,
 * labelled "general market mood, not gold-specific", at weight 0.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import NewsSentiment from '../pages/NewsSentiment';

vi.mock('../hooks/useApi', () => ({
  newsApi: {
    sentimentLatest: vi.fn().mockResolvedValue({ data: null }),
    feed: vi.fn().mockResolvedValue({
      data: {
        articles: [
          { id: '1', title: 'Stocks rally', market_mood: { label: 'bullish', status: 'measured', weight: 0, scope: 'general market mood, not gold-specific' } },
          { id: '2', title: 'Quiet day', market_mood: { label: null, status: 'absent', weight: 0, scope: 'general market mood, not gold-specific' } },
        ],
      },
    }),
  },
}));

describe('market mood on the news page', () => {
  it('shows the reading with its scope label', async () => {
    render(<MemoryRouter><NewsSentiment /></MemoryRouter>);
    const mood = await screen.findByText(/Market mood: bullish/i);
    expect(mood.getAttribute('title')).toBe('general market mood, not gold-specific');
    expect(screen.getAllByText(/not gold-specific/i).length).toBeGreaterThan(0);
  });

  it('shows nothing for an absent reading', async () => {
    render(<MemoryRouter><NewsSentiment /></MemoryRouter>);
    await screen.findByText('Quiet day');
    expect(screen.queryAllByText(/Market mood:/i)).toHaveLength(1);
  });
});
