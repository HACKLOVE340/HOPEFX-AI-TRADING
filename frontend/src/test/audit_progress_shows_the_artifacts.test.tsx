/**
 * The audit's progress page must show the artifacts, or nothing.
 *
 * The complaint that produced this page was *"it shows the same work exactly the
 * same thing … it doesn't show all the progress"* — the work existed and was not
 * visible. A page that then fails quietly is the same complaint one level down,
 * so the failures worth testing are the quiet ones:
 *
 *   * an unreachable summary renders an error, never a page claiming zero
 *     findings — "0 findings" from a failed request is a lie that reads as a
 *     clean audit;
 *   * a row the register still classes `confirmed` is shown with the register's
 *     own word and is NOT counted as fixed — the page may not round a confirmed
 *     defect into progress;
 *   * a finding the register marks as awaiting a verdict is surfaced where the
 *     owner will see it, because the register says the work stopped there;
 *   * every link the page renders points at the backend's own file routes, so a
 *     renamed or moved artifact breaks a link rather than shipping a control
 *     that looks like it does something.
 */
import React from 'react';
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest';
import { render, screen, cleanup, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { AuditProgress } from '../pages/AuditProgress';

// ── A summary shaped exactly like core/review_surfaces.py `_summary` ──────────

const summary = {
  counts: {
    findings: 2, done: 1, awaiting: 1, open: 0, confirmed: 0, other: 0,
    surfaces: 1, harnesses: 1, harnesses_passing: 1, injected: 21, runs: 1, frames: 1,
  },
  findings: [
    {
      rank: '18', id: 'F-48', title: 'another user can delete your alerts',
      status: '**FIXED 2026-10-13**', summary: 'Reproduced with two synthetic accounts.',
      kind: 'done',
    },
    {
      rank: '26', id: 'WP-10', title: 'saved views, and the counts-match-the-scope rule',
      status: '**LANDED 2026-10-13** · UI half AWAITS YOUR VERDICT',
      summary: 'Per-user views, revision-checked.', kind: 'awaiting',
    },
    {
      rank: '5', id: 'F-44', title: 'no page drills into a record',
      status: 'confirmed', summary: 'Every list is a dead end.', kind: 'confirmed',
    },
  ],
  awaiting: [
    {
      rank: '26', id: 'WP-10', title: 'saved views, and the counts-match-the-scope rule',
      status: '**LANDED 2026-10-13** · UI half AWAITS YOUR VERDICT',
      summary: 'Per-user views, revision-checked.', kind: 'awaiting',
    },
  ],
  surfaces: [
    {
      name: 'evidence-inspector.html', group: 'WP-07-step3-inspector',
      summary: 'Eighteen scenes over the inspector.',
      href: '/review/surface/WP-07-step3-inspector/evidence-inspector.html',
    },
  ],
  harnesses: [
    {
      name: 'tests/unit/test_write_route_reachability_is_measured.py',
      harness: 'audit-2026-10/inject_reachability_defects.py',
      injected: 7, survived: 0, bad: 0, verdict: 'PASS', at: '2026-10-13T15:14:35Z',
      href: '/review/evidence/reachability-injected-defects.json',
    },
  ],
  runs: [
    {
      name: 'wp07-prototype-traverse.json', subject: 'evidence-inspector.html',
      kind: 'browser traversal',
      measurement: '18 scenes · 0 console errors · 0 page errors · 0 off-file requests',
      verdict: null, injected: null, href: '/review/evidence/wp07-prototype-traverse.json',
    },
  ],
  frames: [
    { name: 'wp07-prototype-frames-chain-1920.png', href: '/review/evidence/wp07-prototype-frames-chain-1920.png' },
  ],
  evidence: [
    { name: 'wp07-prototype-traverse.json', href: '/review/evidence/wp07-prototype-traverse.json' },
  ],
  documents: [
    { name: 'findings', title: 'FINDINGS.md — the register, every finding in full', href: '/review/doc/findings' },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/audit-progress']}>
      <AuditProgress />
    </MemoryRouter>,
  );
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('the audit progress page shows the artifacts', () => {
  it('renders the register rows, surfaces, frames and harnesses from the summary', async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => summary,
    });
    renderPage();

    expect(await screen.findByText(/F-48/)).toBeTruthy();
    // The surface link points at the backend's own file route, not a rewritten path.
    const surface = screen.getByRole('link', { name: /open evidence-inspector\.html/i });
    expect(surface.getAttribute('href')).toBe('/review/surface/WP-07-step3-inspector/evidence-inspector.html');
    // The frame is rendered as an image the reviewer can look at.
    const frame = screen.getByAltText('wp07-prototype-frames-chain-1920.png') as HTMLImageElement;
    expect(frame.getAttribute('src')).toBe('/review/evidence/wp07-prototype-frames-chain-1920.png');
    // The harness's own numbers, not a slogan about them.
    expect(screen.getByText('inject_reachability_defects.py')).toBeTruthy();
    expect(screen.getByText('PASS')).toBeTruthy();
  });

  it('survives a run whose verdict arrives as an object, and still shows it', async () => {
    // Found live on 2026-10-13: `f33-readiness-live.json` states its verdict as a
    // mapping of per-instance checks, and handed raw to the renderer it took the
    // entire page down (React error #31, "objects are not valid as a React
    // child") — the register replaced by an error card, which is the original
    // "it doesn't show anything" complaint one level down. The backend
    // normalises; this asserts the page cannot be broken by a server that has
    // not been redeployed yet.
    fetchMock.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        ...summary,
        runs: [
          {
            ...summary.runs[0],
            name: 'f33-readiness-live.json',
            verdict: { url_live: { me_is_ok: true }, url_dead: { me_is_503: true } },
          },
        ],
      }),
    });
    renderPage();

    // The page rendered: a register row is on screen rather than an error card.
    expect(await screen.findByText(/F-48/)).toBeTruthy();
    // And the object is shown as text — neither "[object Object]" nor a crash.
    const shown = screen.getByText(/url_live/);
    expect(shown.textContent).toContain('url_dead');
    expect(document.body.textContent).not.toContain('[object Object]');
  });

  it('counts a row the register classes confirmed as confirmed, never as closed', async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200, json: async () => summary });
    renderPage();

    await screen.findByText(/F-48/);
    // Tiles: one closed row, one waiting on the owner, zero confirmed — the
    // summary says so and the page must not decide otherwise.
    expect(screen.getByText('rows the register marks closed')).toBeTruthy();
    const tile = screen.getByText('rows still classed confirmed').closest('div')!.parentElement as HTMLElement;
    expect(within(tile).getByText('0')).toBeTruthy();

    // And the row itself carries the register's verbatim word.
    const row = screen.getByText('no page drills into a record').closest('tr') as HTMLElement;
    expect(within(row).getByText('confirmed')).toBeTruthy();
  });

  it('puts a row awaiting the owner’s verdict in its own section', async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200, json: async () => summary });
    renderPage();

    const heading = await screen.findByText(/Waiting on you/i);
    const section = heading.closest('section') as HTMLElement;
    expect(within(section).getByText(/WP-10/)).toBeTruthy();
    expect(within(section).getByText(/AWAITS YOUR VERDICT/)).toBeTruthy();
  });

  it('shows an error, not a clean register, when the summary cannot be read', async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 503, json: async () => ({}) });
    renderPage();

    expect(await screen.findByText(/HTTP 503/)).toBeTruthy();
    // The decisive assertion: nothing on the page claims a finding count.
    expect(screen.queryByText('findings in the register')).toBeNull();
    expect(screen.queryByText(/^0$/)).toBeNull();
  });

  it('shows an error when the request itself rejects', async () => {
    fetchMock.mockRejectedValue(new Error('network down'));
    renderPage();

    expect(await screen.findByText(/network down/)).toBeTruthy();
    expect(screen.queryByText('findings in the register')).toBeNull();
  });
});
