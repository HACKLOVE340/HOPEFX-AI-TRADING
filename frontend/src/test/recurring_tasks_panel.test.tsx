import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { RecurringTasksPanel } from '../components/ai/RecurringTasksPanel';
import { aiCoreApi, type RecurringTask, type RecurringTasksInventory } from '../hooks/useApi';

const task = (over: Partial<RecurringTask> = {}): RecurringTask => ({
  key: 'eval_schedule',
  title: 'Evaluation suite',
  env_var: 'AI_EVAL_SCHEDULE_HOURS',
  default: 'off',
  on_by_default: false,
  opt_in: true,
  on: false,
  interval_seconds: null,
  interval_human: null,
  interval_source: 'module',
  spends_model_calls: true,
  dispatches_paid_work: false,
  entry_point: 'ai.evals.schedule:run_forever',
  depends_on: '',
  what_it_does: 'Runs the eval suite so the promotion gate has evidence.',
  ...over,
});

const inventory = (over: Partial<RecurringTasksInventory> = {}): RecurringTasksInventory => ({
  generated_at: '2026-11-04T00:00:00Z',
  tasks: [
    task(),
    task({
      key: 'awareness_watchers',
      title: 'Department awareness watchers',
      env_var: 'AI_AWARENESS_INTERVAL_S',
      on_by_default: true,
      opt_in: false,
      on: true,
      interval_seconds: 120,
      interval_human: '2 minutes',
      interval_source: 'default',
      spends_model_calls: false,
      what_it_does: 'Runs every department\u2019s registered watchers.',
    }),
  ],
  totals: { tasks: 2, on: 1, off: 1, spending_now: [], dispatches_paid_work: [] },
  cost_note: 'This reports which loops run and whether they spend. It cannot estimate a bill.',
  ...over,
});

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('the recurring tasks panel', () => {
  it('shows each task with its state and the interval the code applies', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({ data: inventory() } as never);
    render(<RecurringTasksPanel />);

    expect(await screen.findByText('Evaluation suite')).toBeInTheDocument();
    expect(screen.getByText('Department awareness watchers')).toBeInTheDocument();
    expect(screen.getByText('2 minutes')).toBeInTheDocument();
    // The source is shown, so "default" is not read as "somebody turned this on".
    expect(screen.getByText('default')).toBeInTheDocument();
  });

  it('says which loops spend and which only look free', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({ data: inventory() } as never);
    render(<RecurringTasksPanel />);

    expect(await screen.findByText('spends model calls')).toBeInTheDocument();
    expect(screen.getByText('no spend')).toBeInTheDocument();
  });

  it('reports a dispatching loop as a different cost from a spending one', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({
      data: inventory({
        tasks: [task({ key: 'trigger_drain', title: 'Event-triggered task dispatcher', spends_model_calls: false, dispatches_paid_work: true, on: true, interval_human: '0.25 seconds' })],
        totals: { tasks: 1, on: 1, off: 0, spending_now: [], dispatches_paid_work: ['trigger_drain'] },
      }),
    } as never);
    render(<RecurringTasksPanel />);

    expect(await screen.findByText('dispatches paid work')).toBeInTheDocument();
  });

  it('says nothing is spending when nothing is', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({ data: inventory() } as never);
    render(<RecurringTasksPanel />);

    expect(await screen.findByText(/nothing is spending model calls on a schedule/)).toBeInTheDocument();
  });

  it('names the spending loops when they are on', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({
      data: inventory({ totals: { tasks: 2, on: 1, off: 1, spending_now: ['eval_schedule'], dispatches_paid_work: [] } }),
    } as never);
    render(<RecurringTasksPanel />);

    expect(await screen.findByText(/spending now: eval_schedule/)).toBeInTheDocument();
  });

  it('renders a failed read as a refusal, not as an empty table', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockRejectedValue(new Error('403'));
    render(<RecurringTasksPanel />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/could not be read; nothing here is current/);
  });

  it('says an empty registry is a fact about the build, not a clean bill', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({
      data: inventory({ tasks: [], totals: { tasks: 0, on: 0, off: 0, spending_now: [], dispatches_paid_work: [] } }),
    } as never);
    render(<RecurringTasksPanel />);

    await waitFor(() => expect(screen.getByText(/invisible here/)).toBeInTheDocument());
  });

  it('offers no control that could start, stop or re-time a loop', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({ data: inventory() } as never);
    render(<RecurringTasksPanel />);
    await screen.findByText('Evaluation suite');

    // The only button permitted is the retry on a failure, which is not rendered.
    expect(screen.queryAllByRole('button')).toHaveLength(0);
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0);
  });

  it('prints the inventory\u2019s own limit rather than softening it', async () => {
    vi.spyOn(aiCoreApi, 'schedules').mockResolvedValue({ data: inventory() } as never);
    render(<RecurringTasksPanel />);

    expect(await screen.findByText(/cannot estimate a bill/)).toBeInTheDocument();
  });
});
