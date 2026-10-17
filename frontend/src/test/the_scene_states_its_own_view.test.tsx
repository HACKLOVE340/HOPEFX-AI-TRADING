/**
 * The scene's view state is stated in the page, not only drawn on the canvas.
 *
 * The zoom buttons act on a canvas. A redraw is invisible to a screen reader, to a DOM
 * reader and to every automated check that asks "did the result appear on this page?" —
 * which is how three real controls ended up scored as dead in the F-35 census. The HUD now
 * reports the zoom the buttons actually set, so the click's result is a fact the page states.
 */

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { SpatialScene } from '../hub/spatial/SpatialScene';

// jsdom has no 2D canvas: the scene's own drawing is not what this test is about.
beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => null as never);
});

const nodes = [
  { id: 'a', label: 'Desk', kind: 'dept', position: { x: 0, y: 0, z: 0 }, size: 4, measured: true },
  { id: 'b', label: 'Risk', kind: 'risk', position: { x: 2, y: 1, z: 1 }, size: 3, measured: true },
];

describe('the scene states its own view', () => {
  it('reports the zoom the buttons set, and the reset returns it', () => {
    render(<SpatialScene nodes={nodes} edges={[]} describe="Two measured nodes" height={240} />);

    expect(screen.getByTestId('spatial-zoom-readout')).toHaveTextContent('100%');

    fireEvent.click(screen.getByRole('button', { name: /zoom in/i }));
    expect(screen.getByTestId('spatial-zoom-readout')).toHaveTextContent('115%');

    fireEvent.click(screen.getByRole('button', { name: /zoom out/i }));
    expect(screen.getByTestId('spatial-zoom-readout')).toHaveTextContent('100%');

    fireEvent.click(screen.getByRole('button', { name: /zoom in/i }));
    fireEvent.click(screen.getByRole('button', { name: /reset view/i }));
    expect(screen.getByTestId('spatial-zoom-readout')).toHaveTextContent('100%');

    // The wrapper carries the number too, so a probe can read it without parsing text.
    expect(screen.getByTestId('spatial-scene-hud')).toHaveAttribute('data-zoom', '1.000');
  });

  it('clamps the zoom instead of promising more than the scene will draw', () => {
    render(<SpatialScene nodes={nodes} edges={[]} describe="Two measured nodes" height={240} />);
    for (let i = 0; i < 12; i += 1) fireEvent.click(screen.getByRole('button', { name: /zoom in/i }));
    expect(screen.getByTestId('spatial-zoom-readout')).toHaveTextContent('320%');
    for (let i = 0; i < 20; i += 1) fireEvent.click(screen.getByRole('button', { name: /zoom out/i }));
    expect(screen.getByTestId('spatial-zoom-readout')).toHaveTextContent('45%');
  });
});
