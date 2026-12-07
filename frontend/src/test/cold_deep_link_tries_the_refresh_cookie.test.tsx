/**
 * A cold deep link uses the refresh cookie before sending anyone to /login
 * (audit O-01, 2026-12-07).
 *
 * Measured: with valid cookies but empty site storage, a deep link issued only
 * health probes and landed on /login. AuthGuard tried a session restore only
 * when a persisted user was in the store, so clearing storage (not cookies)
 * signed a person out whose session was valid. Every page must work from a
 * cold deep link.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

const auth = vi.hoisted(() => ({
  restoreSessionEx: vi.fn(),
  me: vi.fn(),
}));
vi.mock('../hooks/useApi', () => ({ authApi: auth }));

import { AuthGuard } from '../components/AuthGuard';
import { useStore } from '../store';

const PROFILE = { id: 'u1', username: 'alice', email: 'a@example.test', role: 'user', plan: 'elite' };

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/login" element={<p>sign-in page</p>} />
        <Route path="/portfolio" element={<AuthGuard><p>portfolio page</p></AuthGuard>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  auth.restoreSessionEx.mockReset();
  auth.me.mockReset();
  auth.me.mockResolvedValue({ data: PROFILE });
  // Empty storage: no user, no token, not authenticated.
  useStore.setState({ isAuthenticated: false, token: null, user: null } as never);
});

describe('a cold deep link with an empty store', () => {
  it('restores the session from the refresh cookie and opens the page', async () => {
    auth.restoreSessionEx.mockImplementation(async () => {
      // What _silentRefresh does on success: fetch the profile, setAuth.
      useStore.getState().setAuth('header.eyJleHAiOjk5OTk5OTk5OTl9.sig', PROFILE as never);
      return { token: 'header.eyJleHAiOjk5OTk5OTk5OTl9.sig', definite: false };
    });
    renderAt('/portfolio');
    expect(await screen.findByText('portfolio page')).toBeTruthy();
    expect(auth.restoreSessionEx).toHaveBeenCalledTimes(1);
  });

  it('goes to /login when the cookie is refused, after asking once', async () => {
    auth.restoreSessionEx.mockResolvedValue({ token: null, definite: true });
    renderAt('/portfolio');
    expect(await screen.findByText('sign-in page')).toBeTruthy();
    await waitFor(() => expect(auth.restoreSessionEx).toHaveBeenCalledTimes(1));
  });
});
