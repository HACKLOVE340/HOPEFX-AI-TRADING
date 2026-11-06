import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AiTaskPanel } from '../hub/AiTaskPanel';
import { terminalAnnouncement, type AiTask } from '../hub/aiTasks';
import { api } from '../hooks/useApi';

vi.mock('../hooks/useApi', () => ({
  api: { get: vi.fn(), post: vi.fn() },
}));

const mockedApi = vi.mocked(api, true);

const completedTask = {
  id: 'task-1',
  kind: 'platform_health_sweep',
  operator: 'op-admin',
  created_at: '2026-11-06T10:00:00+00:00',
  status: 'completed',
  cancel_requested: false,
  terminal_at: '2026-11-06T10:00:03+00:00',
  error: null,
  storage: 'in-process history; ends with the API process',
  steps: [
    { tool: 'system_ops.service_health', status: 'ok', allowed: true, value: { available: true }, truncated: false },
    { tool: 'data_ops.feed_health', status: 'refused', allowed: false, reason_codes: ['permission_disabled'] },
    { tool: 'assistant.recent_incidents', status: 'error', error: 'RuntimeError' },
  ],
};

beforeEach(() => {
  mockedApi.get.mockReset();
  mockedApi.post.mockReset();
});

afterEach(() => cleanup());

describe('terminalAnnouncement', () => {
  const base = {
    id: 't', kind: 'platform_health_sweep', operator: 'op', created_at: 'x',
    cancel_requested: false, error: null, storage: 's',
  } as unknown as AiTask;

  it('counts answered, refused and failed steps, never a bare done', () => {
    const task = { ...base, status: 'completed', terminal_at: 't1', steps: [
      { tool: 'a', status: 'ok' }, { tool: 'b', status: 'ok' }, { tool: 'c', status: 'error', error: 'E' },
    ] } as unknown as AiTask;
    const line = terminalAnnouncement(task);
    expect(line).toContain('2 of 3 steps answered');
    expect(line).toContain('1 failed');
    expect(line.endsWith('.')).toBe(true);
  });

  it('a cancellation says what had answered when the stop landed', () => {
    const task = { ...base, status: 'cancelled', terminal_at: 't1', steps: [
      { tool: 'a', status: 'ok' }, { tool: 'b', status: 'pending' },
    ] } as unknown as AiTask;
    expect(terminalAnnouncement(task)).toContain('cancelled; 1 of 2 steps had answered');
  });
});

describe('the governed-task panel', () => {
  it('restores finished tasks from the server instead of re-running them', async () => {
    mockedApi.get.mockResolvedValue({ data: { tasks: [completedTask] } });
    render(<AiTaskPanel />);
    await screen.findByText('Platform tasks');
    await waitFor(() => expect(mockedApi.get).toHaveBeenCalled());
    expect(screen.queryByText(/No governed tasks yet/)).toBeNull();
  });

  it('runs a sweep, streams its progress by polling, and shows what answered', async () => {
    mockedApi.get.mockImplementation((url: string) => {
      if (String(url) === '/ai-core/tasks') {
        return Promise.resolve({ data: { tasks: [] } });
      }
      return Promise.resolve({ data: {
        ...completedTask,
        id: 'task-2',
        status: 'running',
        terminal_at: null,
        steps: completedTask.steps.map((step) => ({ ...step, status: 'running' })),
      } });
    });
    mockedApi.post.mockImplementation((url: string) => {
      if (String(url) === '/ai-core/tasks') {
        return Promise.resolve({ data: { task: {
          ...completedTask,
          id: 'task-2',
          status: 'running',
          terminal_at: null,
          steps: completedTask.steps.map((step) => ({ ...step, status: 'pending' })),
        } } });
      }
      return Promise.reject(new Error('unexpected post'));
    });
    const user = userEvent.setup();
    render(<AiTaskPanel />);
    await screen.findByText('Platform tasks');
    await user.click(screen.getByText('Platform tasks'));
    await user.click(screen.getByRole('button', { name: /Platform health sweep/ }));
    expect(await screen.findByText('running')).toBeDefined();
    // The polling lane picks up the finished state the server owns. The list
    // keeps the task too — that is the restore contract the server honours.
    mockedApi.get.mockImplementation((url: string) => {
      if (String(url) === '/ai-core/tasks') return Promise.resolve({ data: { tasks: [{ ...completedTask, id: 'task-2' }] } });
      return Promise.resolve({ data: { ...completedTask, id: 'task-2' } });
    });
    await screen.findAllByText('answered', {}, { timeout: 3000 });
  });

  it('shows a refusal with its reason codes and an error step by name', async () => {
    mockedApi.get.mockResolvedValue({ data: { tasks: [completedTask] } });
    const user = userEvent.setup();
    render(<AiTaskPanel />);
    await screen.findByText('Platform tasks');
    await user.click(screen.getByText('Platform tasks'));
    expect(await screen.findByText('permission_disabled')).toBeDefined();
    expect(screen.getByText('RuntimeError')).toBeDefined();
    expect(screen.getAllByText('answered').length).toBe(1);
  });

  it('can cancel a running task and says so while the cancel is in flight', async () => {
    mockedApi.get.mockResolvedValue({ data: { tasks: [] } });
    const running = { ...completedTask, id: 'task-3', status: 'running', terminal_at: null };
    mockedApi.post.mockResolvedValue({ data: { task: { ...running, cancel_requested: true } } });
    const user = userEvent.setup();
    // Seed the store through the restore path, then open the panel.
    mockedApi.get.mockResolvedValue({ data: { tasks: [running] } });
    render(<AiTaskPanel />);
    await screen.findByText('Platform tasks');
    await user.click(screen.getByText('Platform tasks'));
    const cancel = await screen.findByRole('button', { name: 'cancel' });
    await user.click(cancel);
    expect(mockedApi.post).toHaveBeenCalledWith('/ai-core/tasks/task-3/cancel');
    expect(await screen.findByText('cancelling…')).toBeDefined();
  });

  it('announces a finished task as one measured sentence, and offers the model-route sweep', async () => {
    mockedApi.get.mockResolvedValue({ data: { tasks: [completedTask] } });
    const user = userEvent.setup();
    render(<AiTaskPanel />);
    await screen.findByText('Platform tasks');
    await user.click(screen.getByText('Platform tasks'));
    // 1 answered, 1 refused, 1 failed — the counts, not a bare "done".
    const announcer = screen.getByRole('status');
    expect(announcer.textContent).toContain('1 of 3 steps answered');
    expect(announcer.textContent).toContain('1 refused');
    expect(announcer.textContent).toContain('1 failed');
    // The operator's model question has its own sweep on the panel.
    const sweep = screen.getByRole('button', { name: /Model route sweep/ });
    mockedApi.post.mockResolvedValue({ data: { task: { ...completedTask, id: 'task-9', status: 'running', terminal_at: null } } });
    await user.click(sweep);
    expect(mockedApi.post).toHaveBeenCalledWith('/ai-core/tasks', { kind: 'model_route_sweep' });
  });

  it('when the surface is unreachable it says so instead of claiming state', async () => {
    mockedApi.get.mockRejectedValue(new Error('down'));
    const user = userEvent.setup();
    render(<AiTaskPanel />);
    await screen.findByText('Platform tasks');
    await user.click(screen.getByText('Platform tasks'));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('could not be reached'));
  });
});
