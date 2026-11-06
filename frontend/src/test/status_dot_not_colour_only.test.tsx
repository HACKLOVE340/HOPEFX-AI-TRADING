/**
 * StatusDot: without a visible label, the status name must still reach assistive
 * tech and the tooltip, so the dot is never colour-only for a screen reader.
 */
import React from 'react';
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StatusDot } from '../components/ui/StatusDot';

describe('StatusDot is not colour-only', () => {
  it('names the status for screen readers when no label is shown', () => {
    const { container } = render(<StatusDot status="error" />);
    expect(container.querySelector('.sr-only')?.textContent).toBe('error');
    expect(container.querySelector('[title]')?.getAttribute('title')).toBe('error');
  });

  it('shows the visible label instead, with no duplicate hidden text', () => {
    const { container } = render(<StatusDot status="connected" label="Live" />);
    expect(container.querySelector('.sr-only')).toBeNull();
    expect(container.textContent).toContain('Live');
  });

  it('hides the decorative dot from assistive tech', () => {
    const { container } = render(<StatusDot status="ok" />);
    expect(container.querySelector('[aria-hidden="true"]')).not.toBeNull();
  });
});
