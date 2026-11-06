/**
 * The AI Core presence screen is the approved reference picture, brought to life.
 *
 * What these tests pin down:
 *  - every element of the picture is present as a named control (five panels,
 *    five base nodes), so none can be dropped quietly;
 *  - each control opens the workspace it stands for;
 *  - the risk lamp follows measured headroom and stays dark when headroom was
 *    never measured (it must not show a level for a number nobody measured);
 *  - the live caption shows the real presence reason.
 */

import { describe, expect, it, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';

import { PresencePicture } from '../hub/PresencePicture';
import type { Presence } from '../hub/presence';

function presence(over: Partial<Presence> = {}): Presence {
  return {
    state: 'idle',
    reason: 'Nothing needs you right now.',
    tone: 'ok',
    intensity: 0.4,
    riskHeadroom: null,
    headroomKnown: false,
    ...over,
  };
}

const onOpen = vi.fn();

function renderPicture(p: Presence) {
  return render(<PresencePicture presence={p} onOpen={onOpen} />);
}

describe('PresencePicture — the reference picture, every element present', () => {
  it('shows the approved reference picture as the scene', () => {
    const { container } = renderPicture(presence());
    const img = container.querySelector('img.ppic-img');
    expect(img).not.toBeNull();
    expect(img?.getAttribute('src')).toBe('/hub/ai-core-presence.webp');
  });

  it('has a named control for each of the five panels', () => {
    renderPicture(presence());
    for (const name of [
      'Presence: open the AI Assistant',
      'Model Route: open AI Core routing',
      'Agents: open AI Core controls',
      'Risk: open the Risk Calculator',
      'Market: open Research',
    ]) {
      expect(screen.getByRole('button', { name })).toBeTruthy();
    }
  });

  it('sits each panel hotspot on the 2026-11-06 print, not the old one', () => {
    // Measured with a grid overlay on the owner's revised artwork. If the
    // artwork changes again, these numbers change with it — deliberately, so
    // a swapped picture cannot ship with the previous print's hit areas.
    const { container } = renderPicture(presence());
    const boxOf = (name: string) =>
      (screen.getByRole('button', { name }) as HTMLElement).style;
    const presenceBox = boxOf('Presence: open the AI Assistant');
    expect(presenceBox.left).toBe('13.4%');
    expect(presenceBox.top).toBe('16%');
    const riskBox = boxOf('Risk: open the Risk Calculator');
    expect(riskBox.left).toBe('62.4%');
    expect(riskBox.width).toBe('27.2%');
    expect(container.querySelector('.ppic-hit--node')).toBeNull();
  });

  it('retired the pedestal controls the 2026-11-06 print removed, and nothing else', () => {
    renderPicture(presence());
    for (const name of ['Simulation', 'Model Governance', 'Transparency', 'Operations', 'Audit']) {
      expect(screen.queryByRole('button', { name })).toBeNull();
    }
    // …and no hotspot lingers over the floor where the pedestals used to be.
    expect(document.querySelectorAll('.ppic-hit--node')).toHaveLength(0);
  });

  it('makes the print’s own invitation real: the bottom band summons the workspace', () => {
    const onSummon = vi.fn();
    render(<PresencePicture presence={presence()} onOpen={onOpen} onSummon={onSummon} />);
    fireEvent.click(screen.getByRole('button', { name: 'AI Hub: summon any workspace' }));
    expect(onSummon).toHaveBeenCalledTimes(1);
  });

  it('renders the summon band as art, not as a dead button, when there is nothing to summon into', () => {
    renderPicture(presence());
    expect(screen.queryByRole('button', { name: 'AI Hub: summon any workspace' })).toBeNull();
  });

  it('opens the workspace each control stands for', () => {
    onOpen.mockClear();
    renderPicture(presence());
    fireEvent.click(screen.getByRole('button', { name: 'Risk: open the Risk Calculator' }));
    fireEvent.click(screen.getByRole('button', { name: 'Market: open Research' }));
    expect(onOpen).toHaveBeenNthCalledWith(1, '/risk-calculator');
    expect(onOpen).toHaveBeenNthCalledWith(2, '/research');
  });

  it('draws the live animation layer and the chest glow', () => {
    const { container } = renderPicture(presence());
    expect(container.querySelectorAll('.ppic-trace').length).toBeGreaterThanOrEqual(5);
    expect(container.querySelector('.ppic-core')).not.toBeNull();
  });
});

describe('PresencePicture — live state', () => {
  it('shows the real presence reason', () => {
    renderPicture(presence({ reason: 'Trading is paused by the kill switch.', state: 'alerting', tone: 'bad' }));
    expect(screen.getByText('Trading is paused by the kill switch.')).toBeTruthy();
  });

  it('keeps the captions inside the presence panel, with the full reason on hover', () => {
    // Regression (2026-11-06 screenshot): the reason used to start high and
    // run long, spilling across the agents panel's glass and turning to mud.
    const { container } = renderPicture(presence({ reason: 'The connection is lost. Everything on screen is frozen.' }));
    const stack = container.querySelector('.ppic-captions');
    expect(stack).not.toBeNull();
    const reason = container.querySelector('.ppic-reason');
    expect(stack?.contains(reason)).toBe(true);
    expect(reason?.getAttribute('title')).toBe('The connection is lost. Everything on screen is frozen.');
  });

  it('keeps the risk lamps dark and says so when headroom was not measured', () => {
    const { container } = renderPicture(presence({ riskHeadroom: null }));
    expect(container.querySelector('.ppic-lamp')).toBeNull();
    expect(screen.getByText('Risk headroom not measured')).toBeTruthy();
  });

  it.each([
    [0.6, 'LOW'],
    [0.3, 'MEDIUM'],
    [0.15, 'HIGH'],
    [0.05, 'CRITICAL'],
  ])('lights the lamp for measured headroom %s as %s', (headroom, word) => {
    const { container } = renderPicture(presence({ riskHeadroom: headroom, headroomKnown: true }));
    expect(container.querySelectorAll('.ppic-lamp').length).toBe(1);
    expect(screen.queryByText('Risk headroom not measured')).toBeNull();
    expect(screen.getByText(new RegExp(`Risk level: ${word}\\.`))).toBeTruthy();
  });

  it('marks the active word from the presence state', () => {
    const { container } = renderPicture(presence({ state: 'thinking', tone: 'info' }));
    expect(container.querySelectorAll('.ppic-word').length).toBe(1);
  });
});
