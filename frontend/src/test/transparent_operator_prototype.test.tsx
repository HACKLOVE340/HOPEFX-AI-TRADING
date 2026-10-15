import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import userEvent from '@testing-library/user-event';
import { TransparentOperatorPrototype } from '../components/ai/TransparentOperatorPrototype';

describe('transparent operator prototype', () => {
  it('starts with measured evidence and can traverse the explanation', async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><TransparentOperatorPrototype /></MemoryRouter>);
    expect(screen.getByText(/Provider reachability, call record/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Next evidence step/i }));
    expect(screen.getByRole('heading', { name: 'Conclusion' })).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Pause explanation/i }));
    expect(screen.getByText(/Paused — explanation is still available/i)).toBeTruthy();
  });

  it('keeps the evidence content while switching form and state', async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><TransparentOperatorPrototype /></MemoryRouter>);
    await user.click(screen.getByRole('button', { name: /^human$/i }));
    expect(screen.getByText(/Human guide/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /^unmeasured$/i }));
    expect(screen.getByText(/no current measurement/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Next evidence step/i }));
    await user.click(screen.getByRole('button', { name: /Next evidence step/i }));
    await user.click(screen.getByRole('button', { name: /Next evidence step/i }));
    expect(screen.getByText(/sequence calibration/i)).toBeTruthy();
  });

  it('supports reduced motion, target follow, and local review decision', async () => {
    const user = userEvent.setup();
    render(<MemoryRouter><TransparentOperatorPrototype /></MemoryRouter>);
    await user.click(screen.getByRole('button', { name: /Follow target: on/i }));
    await user.click(screen.getByRole('button', { name: /Reduced motion: off/i }));
    await user.click(screen.getByRole('button', { name: /approved/i }));
    expect(screen.getByText(/Local prototype decision: approved/i)).toBeTruthy();
  });
});
