import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../hooks/useApi', () => ({
  mlApi: {
    accuracy: vi.fn().mockResolvedValue({
      data: {
        model_id: null,
        accuracy: null,
        precision: null,
        recall: null,
        f1: null,
        sharpe: null,
        win_rate: null,
        total_signals: null,
        evaluated_at: null,
        note: null,
      },
    }),
    models: vi.fn().mockResolvedValue({
      data: [{ model_id: null, name: null, available: null, size_kb: null, trained_at: null }],
    }),
    features: vi.fn().mockResolvedValue({
      data: { features: [{ name: null, importance: null }, null], note: null },
    }),
  },
  mlExtendedApi: {
    health: vi.fn().mockResolvedValue({
      data: { status: null, model_loaded: null, predict_count: null },
    }),
  },
}));

import { MLModelPanel } from '../components/panels/MLModelPanel';

const renderPanel = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <MLModelPanel />
      </MemoryRouter>
    </QueryClientProvider>,
  );
};

describe('ML model panel — serving identity', () => {
  it('says when nothing is promoted and names the paper substitute', async () => {
    const { mlExtendedApi } = await import('../hooks/useApi');
    vi.mocked(mlExtendedApi.health).mockResolvedValueOnce({
      data: {
        status: 'degraded',
        model_loaded: true,
        serving: {
          promoted: null,
          pointer: 'xgb_horizon5_v3',
          pointer_state: 'quarantined',
          paper: { version: 'xgb_horizon5_v3', label: 'paper-only' },
        },
      },
    } as never);
    const { container } = renderPanel();
    await waitFor(() => expect(container.textContent).toContain('No model is promoted'));
    expect(container.textContent).toContain('xgb_horizon5_v3 is quarantined');
    expect(container.textContent).toContain('Paper inference uses xgb_horizon5_v3 under a recorded caveat');
    const banner = container.querySelector('[data-testid="ml-serving"]');
    expect(banner?.getAttribute('data-promoted')).toBe('false');
  });

  it('says which model is promoted when one is', async () => {
    const { mlExtendedApi } = await import('../hooks/useApi');
    vi.mocked(mlExtendedApi.health).mockResolvedValueOnce({
      data: { status: 'ok', model_loaded: true, serving: { promoted: 'xgb_horizon5_v9' } },
    } as never);
    const { container } = renderPanel();
    await waitFor(() => expect(container.textContent).toContain('Serving xgb_horizon5_v9'));
    expect(container.querySelector('[data-testid="ml-serving"]')?.getAttribute('data-promoted')).toBe('true');
  });
});

describe('ML model panel — partial payload regression', () => {
  it('keeps metrics, features, and models renderable when nullable fields are absent', async () => {
    const { container } = renderPanel();

    await waitFor(() => expect(container.textContent).toContain('Total signals'));
    expect(container.textContent).toContain('—');
    expect(container.textContent).not.toMatch(/NaN|undefined/);

    fireEvent.click(screen.getByRole('button', { name: 'Features' }));
    await waitFor(() => expect(container.textContent).toContain('Unknown feature'));
    expect(container.textContent).not.toMatch(/NaN|undefined/);

    fireEvent.click(screen.getByRole('button', { name: 'Models' }));
    await waitFor(() => expect(container.textContent).toContain('Models'));
    expect(container.textContent).not.toMatch(/NaN|undefined/);
  });
});
