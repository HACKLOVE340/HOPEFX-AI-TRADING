/**
 * Zoom on the presence card layer, from the approved AI Core flow prototype
 * (docs/ai/AI_CORE_LAYOUT_DECISION_2026-10-23.md).
 *
 * Zoom changes the scale of the card layer only, between 80% and 140% in steps
 * of 10%. The limits are enforced by disabling the buttons, and Reset returns to 100%.
 */
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { PresenceReferenceCards } from '../hub/PresenceReferenceCards';

const notReady = { ok: false, status: 503, json: async () => ({}) };
const fetcher = vi.fn(async () => notReady) as unknown as typeof fetch;

const mount = async () => {
  await act(async () => {
    render(<PresenceReferenceCards onCommand={vi.fn()} fetcher={fetcher} />);
  });
};

const layer = () => {
  const zoomIn = screen.getByRole('button', { name: 'Zoom in' });
  const scaled = zoomIn.closest('[aria-label="Presence reference panels"]')?.querySelector('div[style*="scale"]') as HTMLElement;
  return { zoomIn, zoomOut: screen.getByRole('button', { name: 'Zoom out' }), reset: screen.getByRole('button', { name: 'Reset zoom' }), scaled };
};

describe('the card layer keeps the dark presence theme', () => {
  it('scopes data-theme="dark" on the layer, so the cards stay dark on a light page', async () => {
    await mount();
    const root = screen.getByLabelText('Presence reference panels');
    expect(root.getAttribute('data-theme')).toBe('dark');
  });
});

describe('zoom on the presence card layer', () => {
  it('starts at 100%', async () => {
    await mount();
    const { reset, scaled } = layer();
    expect(reset.textContent).toBe('Reset');
    expect(scaled.style.transform).toBe('scale(1)');
  });

  it('zooms in and out in steps of 10%', async () => {
    await mount();
    const { zoomIn, zoomOut, scaled } = layer();
    fireEvent.click(zoomIn);
    expect(scaled.style.transform).toBe('scale(1.1)');
    fireEvent.click(zoomOut);
    fireEvent.click(zoomOut);
    expect(scaled.style.transform).toBe('scale(0.9)');
  });

  it('stops at 140% and 80%, and disables the button that would go past', async () => {
    await mount();
    const { zoomIn, zoomOut, scaled } = layer();
    for (let i = 0; i < 10; i += 1) fireEvent.click(zoomIn);
    expect(scaled.style.transform).toBe('scale(1.4)');
    expect(zoomIn).toHaveProperty('disabled', true);
    for (let i = 0; i < 20; i += 1) fireEvent.click(zoomOut);
    expect(scaled.style.transform).toBe('scale(0.8)');
    expect(zoomOut).toHaveProperty('disabled', true);
  });

  it('Reset returns to 100%', async () => {
    await mount();
    const { zoomIn, reset, scaled } = layer();
    fireEvent.click(zoomIn);
    fireEvent.click(zoomIn);
    fireEvent.click(reset);
    expect(scaled.style.transform).toBe('scale(1)');
  });

  it('keeps the cards and their readings inside the zoomed layer', async () => {
    await mount();
    const { scaled } = layer();
    expect(scaled.textContent).toContain('Presence');
    expect(scaled.textContent).toContain('Market');
  });
});
