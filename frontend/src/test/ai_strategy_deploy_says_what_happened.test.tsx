/**
 * The AI Strategy page announced "Strategy deployed to paper trading." for
 * every HTTP 200 from POST /api/brain/deploy-strategy — and the server answers
 * EVERY refusal with 200 and `success: false` ("validation_failed",
 * "validated_not_activated", and since §A24 "dry_run_failed"). So a strategy
 * the server refused was reported to the user as live.
 *
 * §A24 makes that matter: every deploy now runs a dry run first, and the
 * refusals carry the reason ("the strategy raised on 400 of 400 bars …",
 * "net return -12.3% after costs is below the 0.00% floor"). The page must say
 * the server's words, not its own.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import React from 'react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const health = vi.fn();
const generate = vi.fn();
const deploy = vi.fn();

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
    deploy: (...a: unknown[]) => deploy(...a),
    deleteStrategy: vi.fn().mockResolvedValue({ data: {} }),
  },
}));

import AIStrategyGenerator from '../pages/AIStrategyGenerator';

const CODE = 'class GeneratedStrategy(BaseStrategy):\n    pass\n';

const generateThenDeploy = async () => {
  render(<MemoryRouter><AIStrategyGenerator /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText(/describe your strategy/i), { target: { value: 'RSI below 30, buy gold' } });
  fireEvent.click(screen.getByRole('button', { name: /generate strategy/i }));
  fireEvent.click(await screen.findByRole('button', { name: /deploy to paper trading/i }));
};

describe('AIStrategyGenerator says what deploy actually did', () => {
  beforeEach(() => {
    health.mockResolvedValue({ data: { available: true, backend: 'ollama', model: 'llama3' } });
    generate.mockResolvedValue({
      data: { success: true, strategy_name: 'GeneratedStrategy', strategy_code: CODE, backtest: null, iterations: 1 },
    });
    deploy.mockReset();
  });

  it('does not announce a deployment the server refused', async () => {
    deploy.mockResolvedValue({
      data: {
        success: false,
        status: 'dry_run_failed',
        message: "Strategy 'GeneratedStrategy' was NOT deployed: its dry run did not pass (RAISED). The strategy raised on 400 of 400 bars",
        dry_run: { passed: false, reason_code: 'RAISED' },
      },
    });
    await generateThenDeploy();

    expect(await screen.findByText(/was NOT deployed: its dry run did not pass/)).toBeTruthy();
    expect(screen.queryByText(/deployed to paper trading\./i)).toBeNull();
  });

  it('reports a passed dry run in the server\'s words', async () => {
    deploy.mockResolvedValue({
      data: {
        success: true,
        status: 'active',
        message: "Strategy 'GeneratedStrategy' passed its dry run and was deployed and activated for paper trading. Dry run: 15 orders over 400 held-out bars",
        dry_run: { passed: true, reason_code: 'PASSED' },
      },
    });
    await generateThenDeploy();

    expect(await screen.findByText(/passed its dry run and was deployed/)).toBeTruthy();
  });

  it('gives the server room to finish the dry run', () => {
    // A dry run may take up to STRATEGY_DRY_RUN_TIMEOUT_S (180 s by default).
    // At axios's 30 s default the browser abandons a request the server then
    // completes — the same defect generate had, on the deploy that goes live.
    const src = readFileSync(resolve(__dirname, '../hooks/useApi.ts'), 'utf8');
    const m = src.match(/'\/brain\/deploy-strategy', payload, \{ timeout: ([\d_]+) \}/);
    expect(m).not.toBeNull();
    expect(Number((m?.[1] ?? '0').replace(/_/g, ''))).toBeGreaterThanOrEqual(200_000);
  });
});
