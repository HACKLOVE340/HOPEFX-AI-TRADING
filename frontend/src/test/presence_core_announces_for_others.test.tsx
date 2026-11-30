import { describe, expect, it } from 'vitest';
import { render } from '@testing-library/react';
import { PresenceCore } from '../hub/PresenceCore';
import { derivePresence } from '../hub/presence';

const idle = derivePresence({ wsStatus: 'connected', feedStale: false, micOpen: false,
  speaking: false, jobsRunning: 0, jobsQueued: 0, riskHeadroom: null, alert: null, providersReachable: 1 });

describe('PresenceCore carries other components\' sentences in its one polite region', () => {
  it('reads an announce sentence inside the same region as the caption', () => {
    const { container } = render(<PresenceCore presence={idle} announce="1 of 1 panels need attention: Risk." />);
    const regions = container.querySelectorAll('[aria-live="polite"]');
    expect(regions).toHaveLength(1);
    expect(regions[0]!.textContent).toContain(idle.reason);
    expect(regions[0]!.textContent).toContain('1 of 1 panels need attention: Risk.');
  });
});
