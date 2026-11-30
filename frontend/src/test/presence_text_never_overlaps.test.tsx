/**
 * iPad 1390x2000 defects reported by the owner (2026-12-01), reproduced in a
 * Chromium capture of Command center the same day:
 *   - "HOPEFX AI HUB" drawn over the PRESENCE card;
 *   - "RISK HEADROOM 100%" drawn across the face ring.
 * jsdom has no layout, so these pin the structure that keeps them apart; the
 * Playwright capture in docs/audit/evidence/presence-world-port-2026-12-01/
 * measures the boxes.
 */
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';

import { CommandCenter } from '../hub/presence/CommandCenter';
import { PresenceCore } from '../hub/PresenceCore';

const presence = { state: 'idle', tone: 'ok', headline: 'Standing by', detail: '', reason: 'All quiet', intensity: 0.2, riskHeadroom: 1, micOpen: false, visionLive: false } as never;

describe('the wordmark has its own band', () => {
  it('the panel grid starts below the HOPEFX wordmark', () => {
    render(<CommandCenter presence={presence} />);
    const word = screen.getAllByText('HOPEFX')[0]!;
    const band = word.closest('[data-wordmark]') as HTMLElement | null;
    expect(band).not.toBeNull();
    const grid = document.querySelector('[data-panel-grid]') as HTMLElement | null;
    expect(grid).not.toBeNull();
    const top = Number.parseInt(band!.style.top || '0', 10);
    const reserve = Number.parseInt(grid!.style.paddingTop || '0', 10);
    expect(reserve).toBeGreaterThanOrEqual(top + 28);
  });
});

describe('the headroom readout sits below the face ring', () => {
  it('at a large size it is outside the drawn ring box, not overlaid on it', () => {
    render(<PresenceCore presence={presence} reducedMotion size={240} />);
    const label = screen.getByText('Risk headroom');
    const frame = label.closest('section')!.firstElementChild as HTMLElement;
    expect(frame.contains(label)).toBe(false);
  });

  it('in the small dock it stays inside (there is no room below)', () => {
    render(<PresenceCore presence={presence} reducedMotion size={56} />);
    const label = screen.getByText('Risk headroom');
    const frame = label.closest('section')!.firstElementChild as HTMLElement;
    expect(frame.contains(label)).toBe(true);
  });
});
