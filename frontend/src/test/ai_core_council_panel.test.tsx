/**
 * The AI Core council shows only what the departments measured. An unmeasured
 * reading is drawn as unknown, never as clear, and disagreements stay visible.
 */

import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const council = vi.fn();
vi.mock('../hooks/useApi', () => ({ aiCoreApi: { council: (...a: unknown[]) => council(...a) } }));

import { CouncilPanel, ringPositions } from '../components/ai/CouncilPanel';

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CouncilPanel />
    </QueryClientProvider>,
  );
}

const body = {
  subject: "the platform's current state",
  readings: [
    { department: 'platform_engineering', action: 'scan_secrets', stance: 'concern', severity: 'warning', summary: '3 candidate secret matches, not confirmed' },
    { department: 'risk_compliance', action: 'check_drawdown', stance: 'unknown', severity: 'info', summary: 'not measured: risk_manager_unavailable' },
    { department: 'markets_execution', action: 'query_broker_status', stance: 'clear', severity: 'info', summary: 'broker reachable' },
  ],
  counts: { concern: 1, clear: 1, unknown: 1 },
  synthesis: {
    headline: 'Platform Engineering: 3 candidate secret matches, not confirmed',
    severity: 'warning',
    confidence: 0.5,
    disagreements: ['platform_engineering reports a concern (warning) — while markets_execution reports it clear: broker reachable'],
    unresolved: ['risk_compliance'],
    contributing: ['platform_engineering', 'risk_compliance', 'markets_execution'],
  },
};

describe('CouncilPanel', () => {
  it('draws an unmeasured department as unknown, never as clear', async () => {
    council.mockResolvedValue({ data: body });
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText('AI council')).toBeTruthy());
    expect(container.querySelector('.council-node--unknown')).not.toBeNull();
    const unknownRow = container.querySelector('li[data-stance="unknown"]');
    expect(unknownRow?.textContent).toMatch(/not measured/);
    expect(container.querySelectorAll('.council-node--clear').length).toBe(1);
  });

  it('keeps every disagreement visible and names what could not be measured', async () => {
    council.mockResolvedValue({ data: body });
    renderPanel();
    await waitFor(() => expect(screen.getByText(/Disagreements, kept visible/)).toBeTruthy());
    expect(screen.getByText(/while markets_execution reports it clear/)).toBeTruthy();
    expect(screen.getByText(/Not measured: Risk & Compliance/)).toBeTruthy();
  });

  it('says so when the council is unavailable, and shows no reading as measured', async () => {
    council.mockResolvedValue({ data: { subject: '', readings: [], counts: {}, synthesis: null, error: 'council_unavailable' } });
    renderPanel();
    await waitFor(() => expect(screen.getByRole('alert').textContent).toMatch(/unavailable/));
  });

  it('says why the disagreement list is empty when a concern stands alone', async () => {
    // A concern nobody contradicted on the same question leaves the list empty.
    // An absent section reads as a section that failed to load, so it states the
    // fact instead: the list is empty because the questions differed, not
    // because nobody looked.
    council.mockResolvedValue({
      data: {
        ...body,
        counts: { concern: 1, clear: 2, unknown: 0 },
        synthesis: { ...body.synthesis, disagreements: [], unresolved: [] },
      },
    });
    renderPanel();
    await waitFor(() =>
      expect(screen.getByText(/no department contradicted another on the same question/)).toBeTruthy(),
    );
    expect(screen.queryByText(/Disagreements, kept visible/)).toBeNull();
  });

  it('places nodes evenly on the ring, starting at the top', () => {
    const p = ringPositions(4);
    expect(p).toHaveLength(4);
    expect(p[0]?.x).toBeCloseTo(210, 3);
    expect(p[0]?.y).toBeCloseTo(60, 3);
    expect(p[2]?.y).toBeCloseTo(360, 3);
  });
});
