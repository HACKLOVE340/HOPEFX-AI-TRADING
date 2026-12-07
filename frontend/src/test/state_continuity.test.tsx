/**
 * Work in progress survives leaving a page, a reload and the app's own reloads
 * (owner defect class 2026-12-07; standard: docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md §S).
 *
 * "Leaving" is an unmount, which is what a route change does to a page. "A
 * reload" is a fresh store rebuilt from what the store persisted. Every test
 * here failed on the previous tree. Drafts and conversations lived in component
 * state there, so an unmount destroyed them, and an unmount also aborted the
 * reply that was still streaming.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act, waitFor, fireEvent, renderHook } from '@testing-library/react';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const placeOrder = vi.fn();
let streamHandler: ((e: { type: string; text?: string; response?: string }) => void) | null = null;
let finishStream: (() => void) | null = null;

vi.mock('../hooks/useApi', async (orig) => {
  const real = await orig<typeof import('../hooks/useApi')>();
  return {
    ...real,
    tradingApi: { ...real.tradingApi, placeOrder: (...a: unknown[]) => placeOrder(...a) },
    aiAssistantApi: {
      ...real.aiAssistantApi,
      notices: vi.fn(async () => ({ data: { notices: [] } })),
      stream: vi.fn((_m: string, _s: string, _i: unknown, _g: unknown, onEvent: typeof streamHandler) =>
        new Promise<void>((resolve) => { streamHandler = onEvent; finishStream = resolve; })),
    },
  };
});

vi.mock('../components/ConfirmDialog', async (orig) => {
  const real = await orig<typeof import('../components/ConfirmDialog')>();
  return { ...real, useConfirm: () => async () => true };
});

import { useStore } from '../store';
import { usePersistedDraft, useUrlState, hasSecretField } from '../lib/continuity';
import { OrderEntryForm } from '../components/panels/OrderEntryForm';
import Portfolio from '../pages/Portfolio';
import { useChatStream } from '../components/chat/core/useChatStream';

function signIn(id: string) {
  useStore.setState({ user: { id, username: id, role: 'user', plan: 'elite' } as never, isAuthenticated: true } as never);
}

beforeEach(() => {
  placeOrder.mockReset();
  streamHandler = null;
  finishStream = null;
  signIn('alice');
});

const qcWrap = ({ children }: { children: React.ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);

describe('drafts survive leaving and returning, per user, cleared on logout', () => {
  it('a saved draft is there after the component unmounts and mounts again', () => {
    const first = renderHook(() => usePersistedDraft('notes', ''));
    act(() => first.result.current.save('half-typed'));
    first.unmount();
    const second = renderHook(() => usePersistedDraft('notes', ''));
    expect(second.result.current.value).toBe('half-typed');
    expect(second.result.current.restored).toBe(true);
  });

  it('another user never sees it, and logout clears it', () => {
    const a = renderHook(() => usePersistedDraft('notes', ''));
    act(() => a.result.current.save('alice only'));
    a.unmount();
    signIn('bob');
    expect(renderHook(() => usePersistedDraft('notes', '')).result.current.restored).toBe(false);
    signIn('alice');
    act(() => useStore.getState().clearAuth());
    signIn('alice');
    expect(renderHook(() => usePersistedDraft('notes', '')).result.current.restored).toBe(false);
  });

  it('refuses a draft carrying a secret-shaped field', () => {
    const err = vi.spyOn(console, 'error').mockImplementation(() => {});
    const h = renderHook(() => usePersistedDraft<object>('login', {}));
    act(() => h.result.current.save({ user: 'a', password: 'x' }));
    expect(h.result.current.restored).toBe(false);
    expect(hasSecretField({ nested: { apiKey: 1 } })).toBe(true);
    expect(hasSecretField({ qty: '1' })).toBe(false);
    err.mockRestore();
  });

  it('what the store persists to browser storage includes the drafts (a reload restores them)', () => {
    const h = renderHook(() => usePersistedDraft('notes', ''));
    act(() => h.result.current.save('survives reload'));
    const persisted = JSON.parse(localStorage.getItem('hopefx-store') ?? '{}') as { state?: { drafts?: Record<string, unknown> } };
    expect(persisted.state?.drafts?.['alice:notes']).toBe('survives reload');
  });
});

describe('the order ticket comes back as an unsent draft, never as an order', () => {
  const qtyField = () => screen.getByLabelText(/quantity|lots|size/i) as HTMLInputElement;

  it('restores the typed ticket after leaving the page, marked, without sending', async () => {
    const first = render(<OrderEntryForm />, { wrapper: qcWrap });
    fireEvent.change(qtyField(), { target: { value: '0.37' } });
    first.unmount();

    render(<OrderEntryForm />, { wrapper: qcWrap });
    expect(qtyField().value).toBe('0.37');
    expect(screen.getByTestId('order-draft-restored').textContent).toMatch(/nothing has been sent/i);
    expect(placeOrder).not.toHaveBeenCalled();
  });

  it('is cleared when the order is SENT, even when the outcome is unknown', async () => {
    placeOrder.mockRejectedValue({ isAxiosError: true, code: 'ECONNABORTED', message: 'timeout', config: {}, request: {} });
    const first = render(<OrderEntryForm />, { wrapper: qcWrap });
    fireEvent.change(qtyField(), { target: { value: '0.42' } });
    fireEvent.submit(qtyField().closest('form') as HTMLFormElement);
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1));
    first.unmount();

    render(<OrderEntryForm />, { wrapper: qcWrap });
    expect(screen.queryByTestId('order-draft-restored')).toBeNull();
    expect(qtyField().value).toBe('0.01');
  });

  it('a ticket opened pre-filled by its caller is not overwritten by a draft', () => {
    const first = render(<OrderEntryForm />, { wrapper: qcWrap });
    fireEvent.change(qtyField(), { target: { value: '0.37' } });
    first.unmount();
    render(<OrderEntryForm defaultQty="0.05" />, { wrapper: qcWrap });
    expect(qtyField().value).toBe('0.05');
  });
});

describe('the audit T-01 reproductions (2026-12-07)', () => {
  const qtyField = () => screen.getByLabelText(/quantity|lots|size/i) as HTMLInputElement;

  it('/trade: a ticket pre-filled by a signal keeps the edited quantity for that same signal', () => {
    const signal = { defaultSide: 'buy' as const, defaultQty: '0.10', defaultSl: '2300' };
    const first = render(<OrderEntryForm symbol="XAU/USD" {...signal} />, { wrapper: qcWrap });
    fireEvent.change(qtyField(), { target: { value: '7' } });
    first.unmount(); // sidebar away

    const back = render(<OrderEntryForm symbol="XAU/USD" {...signal} />, { wrapper: qcWrap });
    expect(qtyField().value).toBe('7');
    expect(screen.getByTestId('order-draft-restored').textContent).toMatch(/nothing has been sent/i);
    back.unmount();

    // A different signal is a different ticket: it opens with its own figures.
    render(<OrderEntryForm symbol="XAU/USD" defaultSide="sell" defaultQty="0.20" />, { wrapper: qcWrap });
    expect(qtyField().value).toBe('0.20');
    expect(placeOrder).not.toHaveBeenCalled();
  });

  it('/portfolio: the trade-history symbol filter is still there after leaving and coming back', async () => {
    const wrap = ({ children }: { children: React.ReactNode }) => (
      <MemoryRouter>{qcWrap({ children })}</MemoryRouter>
    );
    const first = render(<Portfolio />, { wrapper: wrap });
    const symbolFilter = () => screen.getByRole('textbox', { name: 'Symbol' }) as HTMLInputElement;
    fireEvent.change(symbolFilter(), { target: { value: 'AUDIT-STATE-123' } });
    first.unmount();

    render(<Portfolio />, { wrapper: wrap });
    expect(symbolFilter().value).toBe('AUDIT-STATE-123');
  });
});

describe('URL state restores on back and forward', () => {
  it('a filter set on a page is in the URL, and back/forward bring it back', () => {
    const seen: string[] = [];
    let go: ReturnType<typeof useNavigate> = () => {};
    let setStatus: (v: string) => void = () => {};
    function Page() {
      const [status, set] = useUrlState('status', 'all');
      setStatus = set;
      go = useNavigate();
      const loc = useLocation();
      seen.push(`${loc.pathname}${loc.search}|${status}`);
      return null;
    }
    render(<MemoryRouter initialEntries={['/orders']}><Page /></MemoryRouter>);
    act(() => setStatus('working'));
    act(() => go('/portfolio'));
    act(() => go(-1));
    expect(seen[seen.length - 1]).toBe('/orders?status=working|working');
    act(() => go(1));
    act(() => go(-1));
    expect(seen[seen.length - 1]).toBe('/orders?status=working|working');
  });
});

describe('the assistant conversation outlives the page that shows it', () => {
  it('a reply still streaming when the user leaves finishes, and is there on return', async () => {
    const first = renderHook(() => useChatStream({ profile: 'user', conversationId: 'assistant', withNotices: false }));
    act(() => { first.result.current.send('what is my risk?'); });
    await waitFor(() => expect(streamHandler).not.toBeNull());
    act(() => streamHandler?.({ type: 'delta', text: 'Your open ' }));
    first.unmount(); // the user navigates away mid-reply

    act(() => streamHandler?.({ type: 'delta', text: 'risk is 1.2%.' }));
    act(() => streamHandler?.({ type: 'done', response: 'Your open risk is 1.2%.' }));
    await act(async () => { finishStream?.(); });

    const back = renderHook(() => useChatStream({ profile: 'user', conversationId: 'assistant', withNotices: false }));
    const turns = back.result.current.turns;
    expect(turns.map((t) => t.role)).toEqual(['user', 'assistant']);
    expect(turns[1]?.content).toBe('Your open risk is 1.2%.');
    expect(back.result.current.sending).toBe(false);
  });

  it('is kept per user: another account starts empty', async () => {
    const a = renderHook(() => useChatStream({ profile: 'user', conversationId: 'assistant', withNotices: false }));
    act(() => { a.result.current.send('hello'); });
    await waitFor(() => expect(streamHandler).not.toBeNull());
    act(() => streamHandler?.({ type: 'done', response: 'hi' }));
    await act(async () => { finishStream?.(); });
    a.unmount();
    signIn('bob');
    const b = renderHook(() => useChatStream({ profile: 'user', conversationId: 'assistant', withNotices: false }));
    expect(b.result.current.turns).toEqual([]);
  });
});
