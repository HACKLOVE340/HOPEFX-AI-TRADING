/**
 * Every presence-artwork hotspot must do something when clicked on /ai-core.
 *
 * Measured in Chromium on 2026-11-09 against the built app: "Model Route: open
 * AI Core routing" and "Agents: open AI Core controls" both navigated to
 * `/ai-core` — the page they are drawn on — so a click changed nothing and the
 * presence stayed up. The page now resolves an `/ai-core?tab=` path to its own
 * tab instead of a no-op navigation.
 */

import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { useStore } from '../store';
import { PresencePicture } from '../hub/PresencePicture';
import { tabFromPath } from '../pages/AICore';

const PRESENCE = { state: 'idle', reason: '', tone: 'ok', intensity: 0.3, riskHeadroom: null, headroomKnown: false } as never;
const CHANNELS = { presence: 1, modelRoute: null, agents: null, risk: null, market: null } as never;

describe('presence artwork hotspots', () => {
  it('never targets the bare page they are drawn on', () => {
    const opened: string[] = [];
    render(<PresencePicture presence={PRESENCE} channels={CHANNELS} onOpen={(p) => opened.push(p)} />);
    for (const name of [/Model Route/, /Agents/]) {
      fireEvent.click(screen.getAllByRole('button', { name })[0]!);
    }
    expect(opened).toHaveLength(2);
    for (const path of opened) {
      expect(path).not.toBe('/ai-core');
      expect(tabFromPath(path)).not.toBeNull();
    }
  });

  it('the AI Core page switches to the tab a hotspot names', async () => {
    useStore.setState({ isAuthenticated: true, user: { id: 'o', email: 'o@x', role: 'superadmin', plan: 'enterprise' } as never });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
    const { AICore } = await import('../pages/AICore');
    render(
      // Stage is the world (owner correction 2026-12-01); without WebGL (jsdom)
      // it shows the artwork as its 2D fallback, hotspots wired to the tabs.
      <MemoryRouter initialEntries={['/ai-core?layout=stage']}>
        <QueryClientProvider client={qc}><AICore /></QueryClientProvider>
      </MemoryRouter>,
    );
    fireEvent.click((await screen.findAllByRole('button', { name: /Model Route/ }))[0]!);
    expect(screen.getByRole('tab', { name: 'Model chain', selected: true })).toBeTruthy();
  });

  it('tabFromPath reads only AI Core tab paths', () => {
    expect(tabFromPath('/ai-core?tab=Model%20chain')).toBe('Model chain');
    expect(tabFromPath('/ai-core?tab=Nope')).toBeNull();
    expect(tabFromPath('/research')).toBeNull();
  });
});

describe('the stage column over the artwork', () => {
  it('passes the pointer through on desktop so Agents and Risk can be clicked', async () => {
    // Chromium 1440x900, 2026-11-09: elementFromPoint at the Agents and Risk
    // hotspots returned this column (zIndex 1, full row), not the buttons.
    Object.defineProperty(window, 'innerWidth', { value: 1440, configurable: true });
    useStore.setState({ isAuthenticated: true, user: { id: 'o', email: 'o@x', role: 'superadmin', plan: 'enterprise' } as never });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
    // The stage column is PresenceStage's own layout, mounted through
    // PresencePanel directly: AI Core's Stage layout is now the world.
    const { PresencePanel } = await import('../components/ai/PresencePanel');
    render(
      <MemoryRouter initialEntries={['/ai-core']}>
        <QueryClientProvider client={qc}><PresencePanel composition="stage" ready onOpenPath={() => {}} /></QueryClientProvider>
      </MemoryRouter>,
    );
    const scene = screen.getByLabelText('HOPEFX AI Core reference scene');
    const column = scene.parentElement?.lastElementChild as HTMLElement | null;
    let col: HTMLElement | null = null;
    for (let el = scene.nextElementSibling as HTMLElement | null; el; el = el.nextElementSibling as HTMLElement | null) {
      if (el.style.zIndex === '1') { col = el; break; }
    }
    expect(column).toBeTruthy();
    expect(col).not.toBeNull();
    expect(col!.style.pointerEvents).toBe('none');
  });
});
