import { describe, expect, it, vi } from 'vitest';
import { render, waitFor } from '@testing-library/react';
import { PresenceCore } from '../hub/PresenceCore';
import { derivePresence } from '../hub/presence';

const idle = derivePresence({ wsStatus: 'connected', feedStale: false, micOpen: false,
  speaking: false, jobsRunning: 0, jobsQueued: 0, riskHeadroom: null, alert: null, providersReachable: 1 });
describe('the exact Library artwork attends to measured panels', () => {
  it('moves toward a real target and returns when it disappears', async () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ x: 0, y: 0, width: 220, height: 220, top: 0, left: 0, right: 220, bottom: 220, toJSON: () => ({}) });
    const { container, rerender } = render(<PresenceCore presence={idle} size={220} artwork="library-gold" targetRect={{ x: 500, y: 250, width: 200, height: 100 }} />);
    const img = container.querySelector('img')!;
    await waitFor(() => expect(img.style.transform).toMatch(/^translate\((?!0px, 0px)/));
    expect(img.getAttribute('src')).toContain('library-gold-head.png');
    rerender(<PresenceCore presence={idle} size={220} artwork="library-gold" targetRect={null} />);
    await waitFor(() => expect(img.style.transform).toBe('translate(0px, 0px)'));
    vi.restoreAllMocks();
  });
  it('respects reduced motion even with a measured target', () => {
    const { container } = render(<PresenceCore presence={idle} artwork="library-gold" reducedMotion targetRect={{ x: 500, y: 0, width: 100, height: 100 }} />);
    expect(container.querySelector('img')?.style.transform).toBe('translate(0px, 0px)');
    expect(container.querySelector('img')?.style.transition).toBe('none');
  });
});
