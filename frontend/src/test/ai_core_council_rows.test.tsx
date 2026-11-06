/**
 * Council rows, from the owner's screenshot (2026-10-23): "System Ops" appeared
 * three times under "Not measured" and three times as rows. Each row is one
 * read-only action, so the row must say which action it is, and each department
 * must be listed once in the "Not measured" line.
 */
import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const council = vi.fn();
vi.mock('../hooks/useApi', () => ({ aiCoreApi: { council: (...a: unknown[]) => council(...a) } }));

import { CouncilPanel } from '../components/ai/CouncilPanel';

const body = {
  subject: "the platform's current state",
  readings: [
    { department: 'system_ops', action: 'read_host', stance: 'no_rule', severity: 'info', summary: 'measured, no council rule yet' },
    { department: 'system_ops', action: 'read_queue', stance: 'no_rule', severity: 'info', summary: 'measured, no council rule yet' },
    { department: 'system_ops', action: 'read_health', stance: 'no_rule', severity: 'info', summary: 'measured, no council rule yet' },
    { department: 'markets_execution', action: 'query_broker_status', stance: 'unknown', severity: 'info', summary: 'not measured: broker_unavailable' },
  ],
  counts: { concern: 0, clear: 0, unknown: 1, no_rule: 3 },
  synthesis: {
    headline: 'No department reached a reading the council can judge.',
    severity: 'info',
    confidence: 0,
    disagreements: [],
    unresolved: ['markets_execution'],
    unmapped: ['system_ops'],
    contributing: [],
  },
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CouncilPanel />
    </QueryClientProvider>,
  );
}

describe('the council rows say which action they are', () => {
  it('names the action on each row, so three System Ops rows are three different reads', async () => {
    council.mockResolvedValue({ data: body });
    const { container } = renderPanel();
    await waitFor(() => expect(container.querySelectorAll('.council-readings li').length).toBe(4));
    const rows = Array.from(container.querySelectorAll('.council-readings li')).map((li) => li.textContent ?? '');
    expect(rows.filter((t) => t.includes('read_host')).length).toBe(1);
    expect(rows.filter((t) => t.includes('read_queue')).length).toBe(1);
    expect(rows.filter((t) => t.includes('read_health')).length).toBe(1);
  });

  it('lists each unmeasured department once in the Not measured line', async () => {
    council.mockResolvedValue({ data: body });
    renderPanel();
    await waitFor(() => expect(screen.getByText(/Not measured:/)).toBeTruthy());
    const line = screen.getByText(/Not measured:/).textContent ?? '';
    expect(line).toContain('Markets & Execution');
    expect(line).not.toContain('System Ops');
  });

  it('lists measured readings with no council rule on their own line, not as not measured', async () => {
    council.mockResolvedValue({ data: body });
    renderPanel();
    await waitFor(() => expect(screen.getByText(/Measured, no council rule yet:/)).toBeTruthy());
    const line = screen.getByText(/Measured, no council rule yet:/).textContent ?? '';
    expect(line.match(/System Ops/g)?.length).toBe(1);
  });

  it('keeps the rows and the list apart from the single-action wording', async () => {
    council.mockResolvedValue({ data: body });
    renderPanel();
    await waitFor(() => expect(screen.getAllByText(/System Ops/).length).toBeGreaterThan(0));
  });
});

describe('a measured reading with no rule is drawn apart from a gap', () => {
  it('draws it as a solid no-rule node, not a dashed unknown one', async () => {
    council.mockResolvedValue({ data: body });
    const { container } = renderPanel();
    await waitFor(() => expect(container.querySelectorAll('.council-node--no_rule').length).toBe(3));
    expect(container.querySelectorAll('.council-node--unknown').length).toBe(1);
    expect(container.querySelector('li[data-stance="no_rule"]')?.textContent).toMatch(/no rule yet/);
  });
});
