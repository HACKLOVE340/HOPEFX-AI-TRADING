/**
 * The AI presence shows the risk headroom that the risk bar measures, and never a
 * full ring for a number nobody measured.
 *
 * Before this, `PresencePanel` passed `riskHeadroom: null` unconditionally, so the
 * presence always read "Not measured". The AI Core headroom card that showed the
 * figure had been removed, which left the owner's requirement unmet.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';

import { remainingFraction } from '../lib/risk_headroom';

vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
    speaking: false, listening: false, sttSupported: false, transcript: '', status: null,
  }),
}));

describe('remainingFraction — what the presence may show', () => {
  it('is null when nothing could be measured, so the ring is not drawn full', () => {
    expect(remainingFraction([])).toBeNull();
    expect(remainingFraction([{ used: Number.NaN }])).toBeNull();
  });

  it('is what is left of the nearest rule, the same rule the risk bar names', () => {
    expect(remainingFraction([{ used: 0.3 }])).toBeCloseTo(0.7);
    expect(remainingFraction([{ used: 0.2 }, { used: 0.9 }])).toBeCloseTo(0.1);
  });

  it('clamps: a breach reads empty, never negative', () => {
    expect(remainingFraction([{ used: 1.4 }])).toBe(0);
    expect(remainingFraction([{ used: -0.2 }])).toBe(1);
  });

  it('ignores an unmeasured constraint rather than treating it as spent or free', () => {
    expect(remainingFraction([{ used: Number.NaN }, { used: 0.25 }])).toBeCloseTo(0.75);
  });
});

async function renderPresence(riskHeadroom: number | null | undefined) {
  const { useStore } = await import('../store');
  useStore.setState({ wsStatus: 'connected' });
  const { PresencePanel } = await import('../components/ai/PresencePanel');
  return render(<PresencePanel ready providersReachable={1} riskHeadroom={riskHeadroom} />);
}

beforeEach(() => {
  localStorage.clear();
  Object.defineProperty(window, 'innerWidth', { value: 1600, configurable: true, writable: true });
});

describe('the presence reads the measured headroom', () => {
  it('shows the percentage left when it is measured', async () => {
    await renderPresence(0.7);
    expect(screen.getAllByText('70%').length).toBeGreaterThan(0);
  });

  it('says "Not measured" and never a full figure when it is not', async () => {
    await renderPresence(null);
    expect(screen.getAllByText('Not measured').length).toBeGreaterThan(0);
    expect(screen.queryByText('100%')).toBeNull();
  });
});
