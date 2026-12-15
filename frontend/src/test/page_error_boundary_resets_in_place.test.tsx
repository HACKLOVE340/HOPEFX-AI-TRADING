import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PageErrorBoundary } from '../components/system/PageErrorBoundary';

function FlakyPage({ shouldThrow }: { shouldThrow: boolean }) {
  if (shouldThrow) {
    throw new Error('simulated page crash');
  }
  return <div>Recovered page content</div>;
}

describe('PageErrorBoundary (§S1 L4)', () => {
  it('catches a page render crash and resets in-place without reloading the window', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    try {
      let crash = true;
      const { rerender } = render(
        <PageErrorBoundary>
          <FlakyPage shouldThrow={crash} />
        </PageErrorBoundary>,
      );

      expect(screen.getByRole('alert', { name: 'Page error' })).toBeTruthy();
      expect(screen.getByText(/simulated page crash/i)).toBeTruthy();

      crash = false;
      rerender(
        <PageErrorBoundary>
          <FlakyPage shouldThrow={crash} />
        </PageErrorBoundary>,
      );
      fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
      expect(screen.getByText('Recovered page content')).toBeTruthy();
    } finally {
      spy.mockRestore();
    }
  });
});
