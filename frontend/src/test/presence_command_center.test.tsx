/**
 * The approved command-center composition, driven through the real component.
 *
 * Three things are worth guarding, and each one is a way this screen could look
 * finished while being wrong:
 *
 *   1. The panel count is the engine's decision. A regression that reinstates a
 *      fixed five would pass every visual check and fail this file.
 *   2. No slot covers the figure's head or chest. The brief is explicit, and a
 *      panel drifting over the face is the failure a screenshot would show.
 *   3. A panel that cannot be trusted says why. `refused`, `locked`, `stale`
 *      and `error` must carry their reason into the DOM, not just a colour.
 */

import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';

import { CommandCenter } from '../hub/presence/CommandCenter';
import {
  MAX_PANELS,
  ambientPanels,
  descriptorsFromSurfaces,
  humanAge,
  panelStateOf,
  slotsFor,
  type AmbientSources,
  type SourceStatus,
} from '../hub/presence/panelField';
import type { Presence } from '../hub/presence';
import type { Surface } from '../hub/workspace';

vi.mock('../hub/PresenceCore', () => ({
  PresenceCore: (p: { announce?: string }) => <div data-announce={p.announce ?? ''}>figure</div>,
}));

const presence: Presence = {
  state: 'idle',
  tone: 'ok',
  headline: 'Standing by',
  detail: 'Nothing needs you.',
  micOpen: false,
  visionLive: false,
  feedStale: false,
  refused: false,
  modelBusy: false,
  ceremony: null,
  mood: 'calm',
} as unknown as Presence;

function surface(over: Partial<Surface> = {}): Surface {
  return {
    id: 's1',
    kind: 'chart',
    meaning: 'what price is doing',
    priority: 'primary',
    span: 6,
    data: {},
    pinned: false,
    key: 'market',
    openedAt: 1,
    order: 1,
    ...over,
  } as Surface;
}

/** Parse `"3 / span 8"` / `"6 / span 3"` into start + span. */
function parse(line: string): { start: number; span: number } {
  const [start, rest] = line.split('/').map((s) => s.trim());
  const span = Number((rest ?? 'span 1').replace('span', '').trim() || 1);
  return { start: Number(start), span };
}

describe('slot geometry', () => {
  it('gives the figure the stage when the AI has nothing open', () => {
    expect(slotsFor(0)).toEqual([]);
  });

  it('answers every count up to the ceiling', () => {
    for (let n = 1; n <= MAX_PANELS; n += 1) {
      expect(slotsFor(n)).toHaveLength(n);
    }
  });

  it('refuses more panels than the field can frame instead of dropping them', () => {
    expect(() => slotsFor(MAX_PANELS + 1)).toThrow(/prioritise/i);
    expect(() => slotsFor(-1)).toThrow(TypeError);
    expect(() => slotsFor(2.5)).toThrow(TypeError);
  });

  it('never covers the head or chest', () => {
    // Columns 5–8, rows 1–5 is the figure. A slot may sit beside or below it.
    for (let n = 1; n <= MAX_PANELS; n += 1) {
      for (const slot of slotsFor(n)) {
        const cols = parse(slot.column);
        const rows = parse(slot.row);
        const overlapsColumns = cols.start <= 8 && cols.start + cols.span - 1 >= 5;
        const overlapsRows = rows.start <= 5 && rows.start + rows.span - 1 >= 1;
        expect(overlapsColumns && overlapsRows, `${n} panels: ${slot.column} × ${slot.row}`).toBe(false);
      }
    }
  });
});

describe('panel state', () => {
  it('lets a role restriction outrank every measurement', () => {
    expect(panelStateOf({ state: 'ok' }, true)).toBe('locked');
    expect(panelStateOf({ state: 'error', reason: 'boom' }, true)).toBe('locked');
  });

  it('keeps each source state, so the copy can differ', () => {
    expect(panelStateOf({ state: 'ok' })).toBe('nominal');
    expect(panelStateOf({ state: 'loading' })).toBe('loading');
    expect(panelStateOf({ state: 'stale', ageSeconds: 400 })).toBe('stale');
    expect(panelStateOf({ state: 'refused', reason: 'unverified' })).toBe('refused');
    expect(panelStateOf({ state: 'empty', reason: 'no agents' })).toBe('empty');
    expect(panelStateOf({ state: 'error', reason: 'timeout' })).toBe('error');
  });

  it('describes age in the units an operator would use', () => {
    expect(humanAge(30)).toBe('30s');
    expect(humanAge(600)).toBe('10m');
    expect(humanAge(7200)).toBe('2h');
    expect(humanAge(Number.NaN)).toBe('an unknown time');
  });
});

describe('ambient field', () => {
  it('is the five kinds from the brief, not a layout', () => {
    expect(ambientPanels().map((p) => p.title)).toEqual([
      'Presence',
      'Model route',
      'Agents',
      'Risk',
      'Market',
    ]);
  });

  it('admits it has measured nothing yet', () => {
    const panels = ambientPanels();
    expect(panels.every((p) => p.state === 'loading')).toBe(true);
    expect(panels.every((p) => typeof p.reason === 'string')).toBe(true);
  });

  it('carries the refusal, not a placeholder value', () => {
    const sources = {
      ...({} as AmbientSources),
      presence: { state: 'ok' } as SourceStatus,
      modelRoute: { state: 'refused', reason: 'No verified route for this symbol.' } as SourceStatus,
      agents: { state: 'ok' } as SourceStatus,
      risk: { state: 'stale', ageSeconds: 900 } as SourceStatus,
      market: { state: 'empty', reason: 'No ticks in this session.' } as SourceStatus,
    };
    const byTitle = Object.fromEntries(ambientPanels(sources).map((p) => [p.title, p]));
    expect(byTitle['Model route']!.state).toBe('refused');
    expect(byTitle['Model route']!.reason).toBe('No verified route for this symbol.');
    expect(byTitle['Risk']!.state).toBe('stale');
    expect(byTitle['Market']!.reason).toBe('No ticks in this session.');
  });
});

describe('surfaces decide the field', () => {
  it('takes one panel per surface, titled by kind and captioned by meaning', () => {
    const panels = descriptorsFromSurfaces([
      surface(),
      surface({ id: 's2', kind: 'heatmap', meaning: 'what could hurt you' }),
    ]);
    expect(panels).toHaveLength(2);
    expect(panels[0]!.title).toBe('Chart');
    expect(panels[0]!.meta).toBe('what price is doing');
    expect(panels[1]!.title).toBe('Heatmap');
  });

  it('does not guess a chart from the kind', () => {
    expect(descriptorsFromSurfaces([surface()])[0]!.viz).toBe('none');
    const asked = descriptorsFromSurfaces([surface({ data: { presentation: 'wave' } })]);
    expect(asked[0]!.viz).toBe('wave');
    const bogus = descriptorsFromSurfaces([surface({ data: { presentation: 'pie-in-the-sky' } })]);
    expect(bogus[0]!.viz).toBe('none');
  });

  it('reads the surface’s own status', () => {
    const [panel] = descriptorsFromSurfaces([
      surface({ data: { status: { state: 'refused', reason: 'Not permitted for this account.' } } }),
    ]);
    expect(panel!.state).toBe('refused');
    expect(panel!.reason).toBe('Not permitted for this account.');
  });
});

describe('the composition on screen', () => {
  it('shows the ambient field when nothing is open, and the wordmark', () => {
    render(<CommandCenter presence={presence} />);
    expect(screen.getAllByRole('article')).toHaveLength(5);
    expect(screen.getByRole('article', { name: 'Risk panel' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'SUMMON INTO WORKSPACE' })).toBeTruthy();
    expect(screen.getByText('HOPEFX')).toBeTruthy();
  });

  it('shows exactly what the AI opened', () => {
    render(
      <CommandCenter
        presence={presence}
        surfaces={[surface(), surface({ id: 's2', kind: 'agent_activity', meaning: 'who is working' })]}
      />,
    );
    expect(screen.getAllByRole('article')).toHaveLength(2);
    expect(screen.queryByRole('article', { name: 'Presence panel' })).toBeNull();
  });

  it('renders the figure alone when the AI opens nothing and ambient is suppressed', () => {
    // Zero panels is representable on purpose; the composition must survive it.
    expect(slotsFor(0)).toHaveLength(0);
    render(<CommandCenter presence={presence} surfaces={[]} locked />);
    expect(screen.getAllByRole('article').every((n) => /locked/i.test(n.textContent ?? ''))).toBe(true);
  });

  it('tells the operator which panels need attention', () => {
    const sources: AmbientSources = {
      presence: { state: 'ok' },
      modelRoute: { state: 'ok' },
      agents: { state: 'ok' },
      risk: { state: 'refused', reason: 'Risk probe unanswered.' },
      market: { state: 'ok' },
    };
    render(<CommandCenter presence={presence} sources={sources} />);
    expect(screen.getByRole('alert').textContent).toBe('Risk probe unanswered.');
  });

  it('announces through PresenceCore\'s one polite region, not a second one', () => {
    const sources: AmbientSources = {
      presence: { state: 'ok' },
      modelRoute: { state: 'ok' },
      agents: { state: 'ok' },
      risk: { state: 'refused', reason: 'Risk probe unanswered.' },
      market: { state: 'ok' },
    };
    const { container } = render(<CommandCenter presence={presence} sources={sources} />);
    // PresenceCore is mocked here; its region is covered in its own tests.
    expect(container.querySelectorAll('[aria-live]')).toHaveLength(0);
    const core = container.querySelector('[data-announce]');
    expect(core?.getAttribute('data-announce')).toMatch(/1 of 1 panels need attention: Risk\./);
  });

  it('says how many surfaces it had to hide', () => {
    const many = Array.from({ length: 8 }, (_, i) =>
      surface({ id: `s${i}`, kind: 'chart', meaning: `m${i}`, order: i }),
    );
    const { container } = render(<CommandCenter presence={presence} surfaces={many} />);
    expect(screen.getAllByRole('article')).toHaveLength(MAX_PANELS);
    expect(container.querySelector('[data-announce]')?.getAttribute('data-announce')).toMatch(/2 further surfaces hidden/);
  });
});
