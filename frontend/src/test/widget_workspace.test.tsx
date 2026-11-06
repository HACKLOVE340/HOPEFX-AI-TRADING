import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';

const api = vi.hoisted(() => ({
  widgetLayout: vi.fn(),
  saveWidgetLayout: vi.fn(),
  council: vi.fn(),
  capabilities: vi.fn(),
  defensiveIntelligence: vi.fn(),
  reviewTasks: vi.fn(),
  budget: vi.fn(),
}));
const session = vi.hoisted(() => ({ role: 'superadmin' }));

vi.mock('../hooks/useApi', () => ({ aiCoreApi: api }));
vi.mock('../store', () => ({
  useStore: (selector: (state: { user: { id: string; role: string } }) => unknown) =>
    selector({ user: { id: 'op-1', role: session.role } }),
}));
vi.mock('react-grid-layout', () => ({
  GridLayout: ({ children }: { children: React.ReactNode }) => <div data-testid="grid">{children}</div>,
  useContainerWidth: () => ({ width: 1100, containerRef: { current: null }, mounted: true }),
}));

import { WidgetWorkspace, packPositions, snapSpan, sameOrder } from '../components/ai/WidgetWorkspace';

const SAVED = { layout: ['council', 'risk', 'directory'], sizes: { council: 12, risk: 6, directory: 6 }, source: 'saved', note: null, catalogue: [], default: [], max_widgets: 5 };
const DEFAULT = { ...SAVED, source: 'default', note: 'No saved layout was found. A database error also reads as not found, so this is the default, not a confirmed empty store.' };

function renderWorkspace() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <WidgetWorkspace />
    </QueryClientProvider>,
  );
}

function liveSources() {
  api.council.mockResolvedValue({ data: { departments: [] } });
  api.capabilities.mockResolvedValue({ data: {} });
  api.defensiveIntelligence.mockResolvedValue({ data: { status: 'degraded', unmeasured: [{ metric: 'x', reason: 'y' }] } });
  api.reviewTasks.mockResolvedValue({ data: { tasks: [{ status: 'open' }, { status: 'accepted' }], durable: true } });
  api.budget.mockResolvedValue({ data: {} });
}

beforeEach(() => {
  vi.clearAllMocks();
  session.role = 'superadmin';
  liveSources();
  api.widgetLayout.mockResolvedValue({ data: SAVED });
  api.saveWidgetLayout.mockImplementation(async (payload: { layout: string[]; sizes: Record<string, number> }) => ({ data: { ...payload, saved: true, source: 'saved' } }));
});

describe('pure helpers', () => {
  it('packs widgets left to right and wraps at twelve columns', () => {
    const positions = packPositions(['council', 'risk', 'directory'], { council: 12, risk: 6, directory: 6 });
    expect(positions.map((p) => [p.i, p.x, p.y, p.w])).toEqual([
      ['council', 0, 0, 12],
      ['risk', 0, 3, 6],
      ['directory', 6, 3, 6],
    ]);
  });

  it('snaps a dragged width to the nearest allowed span upward', () => {
    expect(snapSpan(1)).toBe(3);
    expect(snapSpan(5)).toBe(6);
    expect(snapSpan(20)).toBe(12);
  });

  it('compares order exactly', () => {
    expect(sameOrder(['a', 'b'], ['a', 'b'])).toBe(true);
    expect(sameOrder(['a', 'b'], ['b', 'a'])).toBe(false);
  });
});

describe('widget workspace', () => {
  it('shows the saved layout, read-only for a non-superadmin with the reason stated', async () => {
    session.role = 'viewer';
    renderWorkspace();
    expect(await screen.findByText(/You can read the layout\. Save and reset need a superadmin\./)).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Save layout' }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole('button', { name: 'Reset to default' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole('button', { name: /Remove/ })).toBeNull();
  });

  it('says the default is a default, not a confirmed empty store', async () => {
    api.widgetLayout.mockResolvedValue({ data: DEFAULT });
    renderWorkspace();
    expect(await screen.findByText(/not a confirmed empty store/)).toBeTruthy();
  });

  it('reports the layout service as unreachable, with retry and an explicit default, and saving stays off', async () => {
    api.widgetLayout.mockRejectedValue(new Error('network'));
    renderWorkspace();
    const alert = await screen.findByRole('alert');
    expect(within(alert).getByText(/unreachable/)).toBeTruthy();
    expect(within(alert).getByRole('button', { name: 'Retry' })).toBeTruthy();
    fireEvent.click(within(alert).getByRole('button', { name: 'Show default layout' }));
    expect(await screen.findByText(/saving is off until the service responds/)).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Save layout' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('shows an unknown, not a zero, for a widget with no live source', async () => {
    api.widgetLayout.mockResolvedValue({ data: { ...SAVED, layout: ['incidents'], sizes: { incidents: 4 } } });
    renderWorkspace();
    expect(await screen.findByText(/No live incident source is connected yet\. Shown as unknown, not zero\./)).toBeTruthy();
  });

  it('renders live readings from the real sources, not placeholders', async () => {
    renderWorkspace();
    expect(await screen.findByText(/Status: degraded\. Unmeasured values: 1\./)).toBeTruthy();
  });

  it('summarises review tasks from the live review source', async () => {
    api.widgetLayout.mockResolvedValue({ data: { ...SAVED, layout: ['review'], sizes: { review: 4 } } });
    renderWorkspace();
    expect(await screen.findByText(/2 review task\(s\), 1 open\./)).toBeTruthy();
  });

  it('adds a widget into the draft only, and refuses a sixth', async () => {
    renderWorkspace();
    await screen.findByText('Department council');
    fireEvent.click(screen.getByRole('button', { name: 'Add widget' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Recent incidents (no live source yet)' }));
    expect(await screen.findByText(/Added Recent incidents\. Not saved yet\./)).toBeTruthy();
    expect(api.saveWidgetLayout).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Add widget' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Notification policy (no live source yet)' }));
    expect(screen.getByText('5 / 5 widgets')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Add widget' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Budget' }));
    expect(await screen.findByText(/holds at most 5 widgets/)).toBeTruthy();
    expect(screen.getByText('5 / 5 widgets')).toBeTruthy();
  });

  it('removes only after an inline confirm, and cancel keeps the widget', async () => {
    renderWorkspace();
    await screen.findByText('Department council');
    fireEvent.click(screen.getByRole('button', { name: 'Remove Risk status' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.getByText('Risk status')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Remove Risk status' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm remove Risk status' }));
    expect(screen.queryByText('Risk status')).toBeNull();
    expect(screen.getByText(/Removed Risk status\. Not saved yet\./)).toBeTruthy();
  });

  it('moves a widget with the keyboard and saves the new order and spans', async () => {
    renderWorkspace();
    await screen.findByText('Department council');
    fireEvent.click(screen.getByRole('button', { name: 'Move Risk status later' }));
    fireEvent.click(screen.getByRole('button', { name: 'Widen Department directory' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }));
    await waitFor(() =>
      expect(api.saveWidgetLayout).toHaveBeenCalledWith({
        layout: ['council', 'directory', 'risk'],
        sizes: { council: 12, directory: 12, risk: 6 },
      }),
    );
    expect(await screen.findByText('Layout saved.')).toBeTruthy();
  });

  it('keeps the edits and says "not saved" when the database refuses the save', async () => {
    api.saveWidgetLayout.mockRejectedValue({ response: { status: 503, data: { detail: 'The layout was not saved: the database is unavailable. Your edits are still on this page.' } } });
    renderWorkspace();
    await screen.findByText('Department council');
    fireEvent.click(screen.getByRole('button', { name: 'Move Risk status later' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(screen.getByText(/was not saved: the database is unavailable/)).toBeTruthy();
    expect(screen.getByText(/Unsaved changes\. Save layout to keep them\./)).toBeTruthy();
    expect(screen.queryByText('Layout saved.')).toBeNull();
  });

  it('keeps the edits and asks for sign-in when the session expires mid-edit', async () => {
    api.saveWidgetLayout.mockRejectedValue({ response: { status: 401, data: {} } });
    renderWorkspace();
    await screen.findByText('Department council');
    fireEvent.click(screen.getByRole('button', { name: 'Move Risk status later' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }));
    expect(await screen.findByText(/Your session expired\. Your edits are kept on this page\. Sign in again to save\./)).toBeTruthy();
  });

  it('resets only after an inline confirm, and the reset is not saved', async () => {
    renderWorkspace();
    await screen.findByText('Department council');
    fireEvent.click(screen.getByRole('button', { name: 'Move Risk status later' }));
    fireEvent.click(screen.getByRole('button', { name: 'Reset to default' }));
    expect(screen.getByRole('alertdialog', { name: 'Confirm reset' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm reset' }));
    expect(screen.getByText(/Reset to the default layout\. Not saved yet\./)).toBeTruthy();
    expect(api.saveWidgetLayout).not.toHaveBeenCalled();
  });

  it('closes the add dialog on Escape and returns focus to the Add button', async () => {
    renderWorkspace();
    await screen.findByText('Department council');
    const add = screen.getByRole('button', { name: 'Add widget' });
    fireEvent.click(add);
    const dialog = await screen.findByRole('dialog', { name: 'Add a widget' });
    fireEvent.keyDown(dialog, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Add a widget' })).toBeNull();
    expect(document.activeElement).toBe(add);
  });
});
