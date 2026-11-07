/**
 * The Agents and Market panels say something when the data exists — from a
 * measurement, and only from a measurement.
 *
 * Found by audit: `PlaneFacts` declared `activeAgents` and `marketSymbol`, and
 * `PresencePanel` never supplied either, so two of the five ambient panels read
 * `EMPTY` on a plane that was holding both facts. The backend was already
 * measuring them — `/api/ai-core/presence` has the job pool's running count and
 * the feed's symbol — and nothing carried them across.
 *
 * The opposite mistake is the one that would be worse: defaulting the two fields
 * so the panels look alive. `activeAgents` is a number or it is nothing, and a
 * quote symbol is a symbol or it is nothing; both absences render their reason.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';

import {
  ambientPanels,
  sourcesFromPlane,
  valuesFromPlane,
} from '../hub/presence/panelField';

vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
    speaking: false, listening: false, sttSupported: false, transcript: '', status: null,
  }),
}));

beforeEach(() => {
  localStorage.clear();
  Object.defineProperty(window, 'innerWidth', { value: 1600, configurable: true, writable: true });
});

describe('the field draws the two panels when the plane measured them', () => {
  it('marks Agents and Market nominal and prints the measurement', () => {
    const facts = { activeAgents: 3, marketSymbol: 'XAUUSD' };
    const sources = sourcesFromPlane(facts);
    expect(sources.agents).toEqual({ state: 'ok' });
    expect(sources.market).toEqual({ state: 'ok' });
    expect(valuesFromPlane(facts)).toMatchObject({ agents: '3 running', market: 'XAUUSD' });

    const byTitle = Object.fromEntries(ambientPanels(sources, false, valuesFromPlane(facts)).map((p) => [p.title, p]));
    expect(byTitle['Agents']!.state).toBe('nominal');
    expect(byTitle['Agents']!.value).toBe('3 running');
    expect(byTitle['Market']!.state).toBe('nominal');
    expect(byTitle['Market']!.value).toBe('XAUUSD');
  });

  it('an idle pool is a measurement, not an absence', () => {
    const facts = { activeAgents: 0, marketSymbol: 'XAUUSD' };
    expect(sourcesFromPlane(facts).agents).toEqual({ state: 'ok' });
    expect(valuesFromPlane(facts).agents).toBe('0 running');
  });

  it('an unmeasured pool stays empty with its reason, and prints no count', () => {
    const facts = { activeAgents: null, marketSymbol: null };
    const sources = sourcesFromPlane(facts);
    expect(sources.agents.state).toBe('empty');
    expect(sources.agents).toMatchObject({ reason: expect.stringContaining('not reported agent state') });
    expect(sources.market.state).toBe('empty');
    expect(valuesFromPlane(facts)).not.toHaveProperty('agents');
    expect(valuesFromPlane(facts)).not.toHaveProperty('market');

    const byTitle = Object.fromEntries(ambientPanels(sources, false, valuesFromPlane(facts)).map((p) => [p.title, p]));
    expect(byTitle['Agents']!.value).toBeUndefined();
    expect(byTitle['Market']!.value).toBeUndefined();
  });
});

describe('the panel carries the page’s presence snapshot into the field', () => {
  async function renderPresence(props: {
    activeAgents?: number | null;
    marketSymbol?: string | null;
  }) {
    const { useStore } = await import('../store');
    useStore.setState({ wsStatus: 'connected', aiJobs: {} } as never);
    const { PresencePanel } = await import('../components/ai/PresencePanel');
    // The ambient field is the command_center composition (ADR 0045): the
    // default face is the artwork, and these measurements reach the plane
    // through the field.
    return render(<PresencePanel ready composition="command_center" providersReachable={1} riskHeadroom={0.7} {...props} />);
  }

  it('shows the running count and the quoted symbol', async () => {
    await renderPresence({ activeAgents: 3, marketSymbol: 'XAUUSD' });
    expect(screen.getAllByText('3 running').length).toBeGreaterThan(0);
    expect(screen.getAllByText('XAUUSD').length).toBeGreaterThan(0);
  });

  it('shows neither when the plane did not measure them, and says why', async () => {
    await renderPresence({ activeAgents: null, marketSymbol: null });
    expect(screen.queryByText('3 running')).toBeNull();
    expect(screen.queryByText('XAUUSD')).toBeNull();
    expect(screen.getAllByText(/not reported agent state/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/No market quote has arrived/).length).toBeGreaterThan(0);
  });

  it('lets a running job the stream can see reach the panel, but never a zero it cannot', async () => {
    // No pool reading from the server, one job in the live stream: work exists,
    // and the plane says so. With no job in the stream and no pool reading it
    // says nothing at all — an empty stream is not an idle orchestrator.
    const { useStore } = await import('../store');
    const { PresencePanel } = await import('../components/ai/PresencePanel');
    useStore.setState({ wsStatus: 'connected', aiJobs: { 'job-1': { id: 'job-1', state: 'running' } } } as never);
    const { unmount } = render(<PresencePanel ready composition="command_center" providersReachable={1} riskHeadroom={0.7} activeAgents={null} />);
    expect(screen.getAllByText('1 running').length).toBeGreaterThan(0);
    unmount();

    useStore.setState({ wsStatus: 'connected', aiJobs: {} } as never);
    render(<PresencePanel ready composition="command_center" providersReachable={1} riskHeadroom={0.7} activeAgents={null} />);
    expect(screen.queryByText('0 running')).toBeNull();
    expect(screen.getAllByText(/not reported agent state/).length).toBeGreaterThan(0);
  });
});
