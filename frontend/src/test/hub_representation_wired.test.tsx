/**
 * §21 — the representation chooser is wired into the surface that draws.
 *
 * `hub/representation.ts` decides, from the shape of the data, which kind suits
 * it. Before this, nothing called it, so a kind this deployment cannot draw (a
 * map, say) met the sentence "cannot draw a map yet" even when the data was a
 * plain numeric series that a chart could show. These tests drive the real
 * SurfaceView, so a passing test means the decision reaches the screen.
 */
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SurfaceView } from '../hub/SurfaceView';

function surface(kind: string, data?: Record<string, unknown>) {
  return {
    id: 's-1', kind, meaning: 'Gold movement', key: 'unbound-test-key', intent: 'Gold movement',
    priority: 'primary', span: 6, data, status: 'open',
  } as never;
}

describe('a surface with no renderer is drawn as the kind its data suits', () => {
  it('draws a numeric series as a chart and says why', async () => {
    render(<SurfaceView surface={surface('map', { points: [1, 2, 3, 4] })} span={6} focused={false} onClose={() => {}} onPin={() => {}} />);
    expect(await screen.findByText(/Drawn as a chart, not a map/i)).toBeTruthy();
    expect(screen.queryByText(/cannot draw a/i)).toBeNull();
  });

  it('still says it cannot draw when the data suits nothing it has', async () => {
    render(<SurfaceView surface={surface('map', undefined)} span={6} focused={false} onClose={() => {}} onPin={() => {}} />);
    expect(await screen.findByText(/cannot draw a/i)).toBeTruthy();
    expect(screen.queryByText(/Drawn as a/i)).toBeNull();
  });
});
