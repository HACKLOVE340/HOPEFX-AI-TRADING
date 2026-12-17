import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import CanonicalRedirect from '../components/CanonicalRedirect';

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}{location.hash}</output>;
}

describe('CanonicalRedirect', () => {
  it('preserves filters and anchors when moving to the canonical owner', async () => {
    const view = render(
      <MemoryRouter initialEntries={['/status?window=24h#incidents']}>
        <Routes>
          <Route path="/status" element={<CanonicalRedirect to="/system-status" />} />
          <Route path="/system-status" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>,
    );
    await waitFor(() => expect(view.getByTestId('location').textContent).toBe('/system-status?window=24h#incidents'));
  });
});
