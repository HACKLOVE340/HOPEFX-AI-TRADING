/**
 * The microphone gate closes when the tab hides or the window loses focus, and
 * the conversation's press and release drive it. Each of these is a privacy
 * property: a microphone that stays open after the operator has left is the
 * defect listening.ts was written against.
 */
import { describe, expect, it, vi } from 'vitest';
import { act, render } from '@testing-library/react';
import { useEffect } from 'react';
import { useListeningGate } from '../hub/useListeningGate';
import type { Listening } from '../hub/listening';

function Probe({ mic, onGate }: { mic: { start: () => void; stop: () => void }; onGate: (g: Listening) => void }) {
  const gate = useListeningGate(mic);
  useEffect(() => onGate(gate), [gate, onGate]);
  return null;
}

describe('the microphone gate', () => {
  it('opens on press and closes on release', () => {
    const start = vi.fn();
    const stop = vi.fn();
    let gate!: Listening;
    render(<Probe mic={{ start, stop }} onGate={(g) => { gate = g; }} />);
    act(() => gate.press());
    expect(start).toHaveBeenCalledTimes(1);
    act(() => gate.release());
    expect(stop).toHaveBeenCalledTimes(1);
  });

  it('closes the microphone when the window loses focus', () => {
    const start = vi.fn();
    const stop = vi.fn();
    let gate!: Listening;
    render(<Probe mic={{ start, stop }} onGate={(g) => { gate = g; }} />);
    act(() => gate.press());
    act(() => { window.dispatchEvent(new Event('blur')); });
    expect(stop).toHaveBeenCalledTimes(1);
    expect(gate.open).toBe(false);
  });

  it('closes the microphone when the tab is hidden', () => {
    const start = vi.fn();
    const stop = vi.fn();
    let gate!: Listening;
    render(<Probe mic={{ start, stop }} onGate={(g) => { gate = g; }} />);
    act(() => gate.press());
    Object.defineProperty(document, 'hidden', { value: true, configurable: true });
    act(() => { document.dispatchEvent(new Event('visibilitychange')); });
    Object.defineProperty(document, 'hidden', { value: false, configurable: true });
    expect(stop).toHaveBeenCalledTimes(1);
  });
});
