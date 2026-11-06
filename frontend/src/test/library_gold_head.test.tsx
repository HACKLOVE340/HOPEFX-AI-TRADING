import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { PresenceCore } from '../hub/PresenceCore';
import { derivePresence, PRESENCE_STATES } from '../hub/presence';

const idle = derivePresence({ wsStatus: 'connected', feedStale: false, micOpen: false,
  speaking: false, jobsRunning: 0, jobsQueued: 0, riskHeadroom: null, alert: null, providersReachable: 1 });

describe('the Library gold head is preserved without changing operational state', () => {
  it.each(PRESENCE_STATES)('keeps the original artwork for %s', (state) => {
    const { container } = render(<PresenceCore presence={{ ...idle, state, reason: `Measured ${state}` }} artwork="library-gold" />);
    const image = container.querySelector('img');
    expect(image?.getAttribute('src')).toContain('library-gold-head.png');
    expect(image?.getAttribute('aria-hidden')).toBe('true');
    expect(container.querySelector('canvas')).toBeNull();
    expect(screen.getByText(`Measured ${state}`)).toBeTruthy();
    expect(screen.getByText('Not measured')).toBeTruthy();
    expect(screen.queryByText('0%')).toBeNull();
  });
  it('retains the procedural representation for other callers', () => {
    const { container } = render(<PresenceCore presence={idle} />);
    expect(container.querySelector('canvas')).toBeTruthy();
    expect(container.querySelector('img')).toBeNull();
  });
});
