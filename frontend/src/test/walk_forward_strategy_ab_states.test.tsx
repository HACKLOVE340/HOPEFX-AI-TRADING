import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { apiGet, apiPost, templates, nodeTypes, deploy, strategies } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  templates: vi.fn(),
  nodeTypes: vi.fn(),
  deploy: vi.fn(),
  strategies: vi.fn(),
}));

vi.mock('../hooks/useApi', () => ({
  api: { get: apiGet, post: apiPost },
  backtestApi: { strategies },
  nocodeApi: { templates, nodeTypes, deploy },
}));
vi.mock('../hooks/useTradeableSymbols', () => ({
  useTradeableSymbols: () => ({
    symbols: [{ symbol: 'XAUUSD', pair: 'XAU/USD', label: 'Gold (XAU/USD)' }],
    pairs: ['XAU/USD'], source: 'server', loading: false, failed: false, total: 1,
  }),
}));
vi.mock('../components/system/PageShell', () => ({
  PageShell: ({ title, children, actions }: { title: string; children: React.ReactNode; actions?: React.ReactNode }) => (
    <main><h1>{title}</h1>{actions}<div>{children}</div></main>
  ),
}));
vi.mock('../components/system/PayloadWorkspace', () => ({ PayloadWorkspace: () => null }));
vi.mock('../hub/spatial/liveBoard', () => ({ useLiveBoard: () => ({}) }));
vi.mock('../components', () => ({ RelatedPages: () => null }));

import WalkForward from '../pages/WalkForward';
import StrategyBuilder from '../pages/StrategyBuilder';
import ABTesting from '../pages/ABTesting';

const wrap = (node: React.ReactElement) => render(<MemoryRouter>{node}</MemoryRouter>);

beforeEach(() => {
  vi.clearAllMocks();
  strategies.mockResolvedValue({ data: { strategies: ['rsi', 'bollinger'] } });
  templates.mockResolvedValue({ data: { templates: [{ id: 't1', name: 'Template', parameters: {} }] } });
  nodeTypes.mockResolvedValue({ data: { node_types: {} } });
});
afterEach(() => cleanup());

describe('walk-forward, strategy builder, and A/B operation states', () => {
  it('runs walk-forward in place and renders a successful empty result explicitly', async () => {
    apiGet
      .mockRejectedValueOnce({ response: { status: 404, data: { detail: 'No walk-forward results found.' } } })
      .mockResolvedValueOnce({ data: { run_id: 'wf-1', status: 'completed', folds: [] } });
    apiPost.mockResolvedValue({ data: { run_id: 'wf-1', status: 'running' } });

    wrap(<WalkForward />);
    await waitFor(() => expect(screen.getByText(/No walk-forward results yet/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Run walk-forward/i }));
    await waitFor(() => expect(apiPost).toHaveBeenCalledWith('/backtesting/walk-forward/run', expect.objectContaining({ strategy: 'rsi', symbol: 'XAUUSD' })));
    await waitFor(() => expect(screen.getByText(/completed without fold results/i)).toBeInTheDocument());
  });

  it('preserves a structured server refusal when deploying a no-code strategy', async () => {
    deploy.mockRejectedValue({ response: { status: 422, data: { detail: { error: 'unsupported_template', message: 'Template is not deployable.', remedy: ['Choose a supported template.'] } } } });
    wrap(<StrategyBuilder />);
    await waitFor(() => expect(screen.getByRole('button', { name: /Template/i })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /Template/i }));
    fireEvent.click(screen.getByRole('button', { name: /Deploy Strategy/i }));
    await waitFor(() => expect(screen.getByText(/Deployment refused/i)).toBeInTheDocument());
    expect(screen.getByText('Choose a supported template.')).toBeInTheDocument();
  });

  it('uses the server strategy registry and names an empty A/B history', async () => {
    apiGet.mockResolvedValue({ data: { tests: [] } });
    wrap(<ABTesting />);
    await waitFor(() => expect(screen.getByText(/No A\/B tests have been run yet/i)).toBeInTheDocument());
    expect(screen.getAllByRole('option', { name: 'rsi' })).toHaveLength(2);
    expect(screen.queryByRole('option', { name: 'MovingAverageCrossover' })).toBeNull();
  });
});
