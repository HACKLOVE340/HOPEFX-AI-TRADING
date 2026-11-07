import { describe, expect, it } from 'vitest';
import { attentionFrom, idleMotion } from '../hub/attention';

describe('attention — whether anybody is looking, without a camera', () => {
  it('nothing supplied is unknown, not away', () => {
    const a = attentionFrom({});
    expect(a.state).toBe('unknown');
    expect(a.reason).toContain('not measured');
    expect(a.usedCamera).toBe(false);
  });

  it('a hidden tab or an unfocused window is away, with the reason named', () => {
    expect(attentionFrom({ visible: false }).reason).toContain('hidden');
    expect(attentionFrom({ visible: true, focused: false }).reason).toContain('focus');
  });

  it('visible and focused without input recency is present, not engaged', () => {
    expect(attentionFrom({ visible: true, focused: true }).state).toBe('present');
  });

  it('past the idle window the operator is present but not interacting', () => {
    const a = attentionFrom({ visible: true, focused: true, msSinceInput: 61_000 });
    expect(a.state).toBe('present');
    expect(a.reason).toContain('61s');
  });

  it('fresh input is engaged', () => {
    expect(attentionFrom({ visible: true, focused: true, msSinceInput: 5_000 }).state).toBe('engaged');
  });
});

describe('idleMotion — how much the presence moves while nothing happens', () => {
  const at = (state: string) => attentionFrom(state === 'engaged'
    ? { visible: true, focused: true, msSinceInput: 0 }
    : state === 'away' ? { visible: false } : { visible: true, focused: true });

  it('reduced motion is a floor, not a weight', () => {
    expect(idleMotion(at('engaged'), true).amplitude).toBe(0);
    expect(idleMotion(at('engaged'), true).reason).toContain('reduced motion');
  });

  it('away animates nothing — an empty room gets no frames', () => {
    expect(idleMotion(at('away')).amplitude).toBe(0);
  });

  it('engaged breathes lightly; present breathes fully', () => {
    expect(idleMotion(at('engaged')).amplitude).toBe(0.4);
    expect(idleMotion(at('present')).amplitude).toBe(1);
  });

  it('unknown keeps breathing rather than appearing dead', () => {
    expect(idleMotion(attentionFrom({})).amplitude).toBe(1);
    expect(idleMotion(attentionFrom({})).reason).toContain('unknown');
  });
});
