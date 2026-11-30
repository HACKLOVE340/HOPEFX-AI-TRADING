import { describe, it, expect } from 'vitest';
import fixture from './fixtures/smart_turn_features_numpy.json';
import { whisperLogMel, last8Seconds, N_FRAMES, N_MELS } from '../hub/smartTurnFeatures';

function signal(): Float32Array {
  const x = new Float32Array(50000);
  for (let n = 0; n < x.length; n += 1) x[n] = 0.2 * Math.sin(0.031 * n) + 0.1 * Math.sin(0.17 * n) * Math.cos(0.0011 * n);
  return x;
}

describe('smart-turn features in TypeScript match the numpy reference', () => {
  it('has the model input shape', () => {
    const f = whisperLogMel(signal());
    expect(f.length).toBe(N_MELS * N_FRAMES);
    expect(N_MELS).toBe(80);
    expect(N_FRAMES).toBe(800);
  });

  it('agrees with numpy on 304 sampled cells to 1e-4 and on the mean', () => {
    const f = whisperLogMel(signal());
    let worst = 0;
    for (const [m, t, v] of fixture.cells as [number, number, number][]) {
      worst = Math.max(worst, Math.abs(f[m * N_FRAMES + t]! - v));
    }
    expect(worst).toBeLessThan(1e-4);
    const mean = f.reduce((a, b) => a + b, 0) / f.length;
    expect(Math.abs(mean - fixture.mean)).toBeLessThan(1e-5);
  });

  it('pads short audio at the start and keeps the end of long audio', () => {
    const p = last8Seconds(new Float32Array([1, 2, 3]));
    expect(p.length).toBe(128000);
    expect(p[0]).toBe(0);
    expect(p[127999]).toBe(3);
  });
});
