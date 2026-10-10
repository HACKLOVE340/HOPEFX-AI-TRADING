/**
 * Notebook execution is superadmin + 2FA only (commit 9d03b56), and the Admin
 * Jobs panel is the superadmin's way to run heavy fixed jobs.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, act, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useStore } from '../store';
import { api, researchApi, adminJobsApi, NOTEBOOK_RESTRICTED_MESSAGE } from '../hooks/useApi';
import AdminJobsPanel from '../pages/settings/AdminJobsPanel';
import ResearchPage from '../pages/ResearchPage';

const JOBS = [{
  id: 'retrain_model', title: 'Retrain model', description: 'Retrains the macro model.',
  options: { years: ['4', '8'] }, timeout_s: 3600, running_run_id: null,
}];
const run = (status: string, extra: object = {}) => ({
  data: { run_id: 'r1', job_id: 'retrain_model', status, started_at: 't0', finished_at: null,
    exit_code: null, output_tail: 'epoch 1', ...extra },
});
const forbidden = { response: { status: 403, data: { detail: 'nope' } } };
const asUser = (role: string) =>
  useStore.setState({ token: 't', isAuthenticated: true, user: { id: 'u', email: 'a@b.c', username: 'x', role } as never });

beforeEach(() => { vi.restoreAllMocks(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

describe('runNotebook', () => {
  it('maps 403 to the restriction message', async () => {
    vi.spyOn(api, 'post').mockRejectedValue(forbidden);
    await expect(researchApi.runNotebook('n1')).rejects.toMatchObject({
      message: 'Running notebook code is restricted to super admins (2FA).',
    });
    expect(NOTEBOOK_RESTRICTED_MESSAGE).toMatch(/super admins \(2FA\)/);
  });
});

describe('Research page', () => {
  it('shows a trader the restriction and a disabled, named Run button', async () => {
    asUser('trader');
    vi.spyOn(api, 'get').mockImplementation((url: string) => Promise.resolve({
      data: url.includes('templates') ? { templates: [] } : { notebooks: [{
        notebook_id: 'n1', title: 'Gold NB', description: '', status: 'draft', template: 't',
        symbol: 'XAUUSD', timeframe: 'H1', created_at: '', updated_at: '' }], total: 1 },
    }) as never);
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ResearchPage /></MemoryRouter></QueryClientProvider>);
    fireEvent.click(await screen.findByText('Gold NB'));
    const btn = await screen.findByRole('button', { name: /run notebook/i });
    expect(btn).toBeDisabled();
    expect(screen.getAllByText(/restricted to super admins \(2FA\)/i).length).toBeGreaterThan(0);
  });
});

describe('Admin Jobs panel', () => {
  it('is hidden for non-superadmins and never calls the API', () => {
    asUser('admin');
    const get = vi.spyOn(api, 'get');
    const { container } = render(<AdminJobsPanel />);
    expect(container).toBeEmptyDOMElement();
    expect(get).not.toHaveBeenCalled();
  });

  it('Start posts the chosen enumerated options after a confirm', async () => {
    asUser('superadmin');
    vi.spyOn(api, 'get').mockImplementation((url: string) =>
      Promise.resolve(url.endsWith('/admin/jobs') ? { data: JOBS } : run('running')) as never);
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { run_id: 'r1' } } as never);
    render(<AdminJobsPanel />);
    const sel = await screen.findByLabelText(/years/i);
    fireEvent.change(sel, { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: /start retrain model/i }));
    expect(post).not.toHaveBeenCalled();          // confirm first
    fireEvent.click(screen.getByRole('button', { name: /confirm start/i }));
    await waitFor(() => expect(post).toHaveBeenCalledWith('/admin/jobs/retrain_model/start', { options: { years: '4' } }));
  });

  it('polls every 2s while running and stops at a terminal status; Cancel works', async () => {
    asUser('superadmin');
    let status = 'running';
    const get = vi.spyOn(api, 'get').mockImplementation((url: string) =>
      Promise.resolve(url.endsWith('/admin/jobs') ? { data: JOBS } : run(status, status === 'running' ? {} : { exit_code: 0 })) as never);
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { run_id: 'r1' } } as never);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    render(<AdminJobsPanel />);
    fireEvent.click(await screen.findByRole('button', { name: /start retrain model/i }));
    fireEvent.click(screen.getByRole('button', { name: /confirm start/i }));
    await screen.findByText(/epoch 1/);
    const runGets = () => get.mock.calls.filter(c => String(c[0]).includes('/runs/')).length;
    const before = runGets();
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    expect(runGets()).toBeGreaterThan(before);
    fireEvent.click(screen.getByRole('button', { name: /cancel run/i }));
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(post).toHaveBeenCalledWith('/admin/jobs/runs/r1/cancel');
    status = 'cancelled';
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });
    const settled = runGets();
    await act(async () => { await vi.advanceTimersByTimeAsync(7000); });
    expect(runGets()).toBe(settled);
  });

  it('shows a 409 plainly', async () => {
    asUser('superadmin');
    vi.spyOn(api, 'get').mockResolvedValue({ data: JOBS } as never);
    vi.spyOn(api, 'post').mockRejectedValue({ response: { status: 409, data: { detail: 'already running' } } });
    render(<AdminJobsPanel />);
    fireEvent.click(await screen.findByRole('button', { name: /start retrain model/i }));
    fireEvent.click(screen.getByRole('button', { name: /confirm start/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/already running/i);
  });
});
void adminJobsApi;
