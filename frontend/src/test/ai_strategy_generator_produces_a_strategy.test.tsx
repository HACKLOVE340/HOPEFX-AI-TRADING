/**
 * "AI strategy doesn't work — it doesn't generate one." Three browser-side
 * causes, each reproduced against the page before it was fixed:
 *
 * 1. The request was cut off at 30 s. `aiStrategyApi.generate` used the
 *    default axios timeout while the server runs up to three model calls of
 *    up to 120 s each — so any real generation died in the browser as
 *    "timeout of 30000ms exceeded" while the server kept working.
 * 2. A result with code but `success: false` (best attempt below the Sharpe
 *    target) rendered as "Generation failed" with the code hidden — the
 *    strategy existed and the page threw it away.
 * 3. Errors showed axios's message ("Request failed with status code 403")
 *    rather than the server's reason ("Role 'admin' required").
 *
 * And the banner told every deployment to set ANTHROPIC_API_KEY or
 * OPENAI_API_KEY, which is wrong for one running a local model.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import React from 'react';

const health = vi.fn();
const generate = vi.fn();

vi.mock('../hooks/useApi', () => ({
  // The shared AI identity banner mounts ModelRouteBadge, which reads the
  // assistant route status. Declared here so the page's full surface is mocked.
  aiAssistantApi: {
    status: () => Promise.resolve({ data: { ready: false, detail: 'No provider credentials on this deployment.' } }),
  },
  llmApi: { health: (...a: unknown[]) => health(...a) },
  aiStrategyApi: {
    history: vi.fn().mockResolvedValue({ data: { strategies: [] } }),
    generate: (...a: unknown[]) => generate(...a),
    deploy: vi.fn().mockResolvedValue({ data: {} }),
    deleteStrategy: vi.fn().mockResolvedValue({ data: {} }),
  },
}));

import AIStrategyGenerator from '../pages/AIStrategyGenerator';

const CODE = 'class GeneratedStrategy(BaseStrategy):\n    pass\n';

const run = async () => {
  render(<MemoryRouter><AIStrategyGenerator /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText(/describe your strategy/i), { target: { value: 'RSI below 30, buy gold' } });
  fireEvent.click(screen.getByRole('button', { name: /generate strategy/i }));
};

describe('AIStrategyGenerator produces a strategy', () => {
  beforeEach(() => {
    health.mockResolvedValue({ data: { available: true, backend: 'ollama', model: 'llama3' } });
    generate.mockReset();
  });

  it('shows a static-only strategy and says it was not run', async () => {
    generate.mockResolvedValue({
      data: {
        success: true, strategy_name: 'GeneratedStrategy', strategy_code: CODE, backtest: null, iterations: 1,
        execution: 'static_only', provider: 'ollama', model: 'llama3',
        notice: 'It was NOT executed or backtested (LLM_CODE_EXECUTION_ENABLED=false).',
      },
    });
    await run();

    expect(await screen.findByText(/NOT executed or backtested/)).toBeTruthy();
    expect(screen.getByText(/ollama · llama3/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /show generated python code/i }));
    expect(screen.getByText(/class GeneratedStrategy/)).toBeTruthy();
  });

  it('keeps the code of a best attempt that missed its target', async () => {
    generate.mockResolvedValue({
      data: {
        success: false, strategy_name: 'GeneratedStrategy', strategy_code: CODE, iterations: 3,
        backtest: { total_return_pct: 1.2, sharpe_ratio: 0.4, max_drawdown_pct: -3, win_rate: 51, total_trades: 9 },
        notice: 'Best of 3 attempts shown: its backtest Sharpe (0.40) did not reach the target (1.50).',
      },
    });
    await run();

    expect(await screen.findByText(/did not reach the target/)).toBeTruthy();
    expect(screen.queryByText(/generation failed/i)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /show generated python code/i }));
    expect(screen.getByText(/class GeneratedStrategy/)).toBeTruthy();
  });

  it("shows the server's reason, not axios's", async () => {
    generate.mockImplementation(() => Promise.reject(Object.assign(new Error('Request failed with status code 403'), {
      response: { status: 403, data: { detail: "Role 'admin' required, caller has 'trader'" } },
    })));
    await run();

    expect(await screen.findByText(/role 'admin' required/i)).toBeTruthy();
    expect(screen.queryByText(/status code 403/)).toBeNull();
  });

  it('names the local model when that is what is configured', async () => {
    render(<MemoryRouter><AIStrategyGenerator /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/ollama/i)).toBeTruthy());
  });

  it("explains an unavailable backend with the server's own detail", async () => {
    health.mockResolvedValue({
      data: { available: false, backend: null, detail: 'Hosted AI vendors are blocked: no saved egress policy.' },
    });
    render(<MemoryRouter><AIStrategyGenerator /></MemoryRouter>);
    expect(await screen.findByText(/AI backend not configured/i)).toBeTruthy();
    expect(screen.getByText(/no saved egress policy/i)).toBeTruthy();
  });
});
