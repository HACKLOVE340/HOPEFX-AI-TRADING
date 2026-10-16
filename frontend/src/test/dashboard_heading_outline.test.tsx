/**
 * The dashboard must expose a heading outline, and its metrics must drill through.
 *
 * F173 and F187, both of which the audit register described from a grep of
 * `Dashboard.tsx` and both of which that grep got wrong.
 *
 * **F187 — "1 onClick handler, the metrics do not drill through".** They do.
 * `StatCard` renders a react-router `<Link>` when given `to`, with a 44px
 * minimum target, a chevron affordance and an `aria-label` naming the figure
 * and its destination. The five standing tiles and six command-strip figures
 * now link out. Counting `onClick` measured the wrong mechanism.
 *
 * **F173 — "renders zero h1-h3".** The page renders exactly one `<h1>`, from
 * the shared `<PageHeader>` component, which a grep of this file cannot see.
 *
 * What was genuinely missing is the level below it. The seven section titles —
 * Live Equity Curve, Open Positions, Active Signals, Market Regime, Risk
 * Snapshot, ML Model Accuracy, Quick Navigation — were `<span>`s carrying a
 * `cardTitle` style. Visually they read as headings; to a screen reader they
 * are decoration, so the page offers one landmark and no way to move between
 * its seven regions.
 *
 * These assertions run against the rendered DOM rather than the source, which
 * is the only way to see a heading a child component contributes.
 */

import React from 'react';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

/** The stylesheet, read as text: jsdom lays nothing out, so sizes are asserted at the source. */
const css = (): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'index.css'), 'utf8');
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

// Both API surfaces the page touches. `tradingApi.regime` was missed on the
// first pass and every assertion failed on an unhandled rejection rather than
// on what it was asserting — a red for the wrong reason is not a red.
vi.mock('../hooks/useApi', () => ({
  mlApi: { accuracy: vi.fn().mockResolvedValue({ data: { models: [] } }) },
  tradingApi: {
    regime: vi.fn().mockResolvedValue({ data: { regime: 'unknown' } }),
    equityCurve: vi.fn().mockResolvedValue({ data: [] }),
  },
}));

// lightweight-charts touches canvas APIs jsdom does not implement, and the
// chart is not the subject here.
vi.mock('lightweight-charts', () => ({
  createChart: () => ({
    addSeries: () => ({ setData: vi.fn(), update: vi.fn() }),
    applyOptions: vi.fn(),
    timeScale: () => ({ fitContent: vi.fn() }),
    remove: vi.fn(),
  }),
  AreaSeries: {},
  ColorType: { Solid: 'solid' },
}));

import Dashboard from '../pages/Dashboard';
import { useStore } from '../store';

// The stat row renders a skeleton until an account arrives, so without this the
// F187 assertions below fail on an absent element rather than on an absent
// link — a red for the wrong reason.
const seedAccount = () =>
  useStore.setState({
    account: {
      balance: 10_000,
      equity: 10_250,
      daily_pnl: 250,
      daily_pnl_pct: 2.5,
      total_pnl: 1_000,
      win_rate: 61.5,
      sharpe_ratio: 1.8,
      max_drawdown: 4.2,
      open_trades: 3,
    },
  } as never);

const renderDashboard = () => {
  seedAccount();
  // App.tsx mounts a QueryClientProvider above every route, so this harness was
  // under-specified rather than minimal: it happened to work only while the
  // Dashboard owned no queries of its own. RiskHeadroomPanel added one, and a
  // harness that does not mount what production always mounts fails for a
  // reason the page does not have.
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );
};

describe('Dashboard heading outline — F173', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders exactly one h1', () => {
    renderDashboard();
    const h1s = screen.getAllByRole('heading', { level: 1 });
    expect(h1s).toHaveLength(1);
    expect(h1s[0]).toHaveTextContent(/dashboard/i);
  });

  it('gives every section a heading, so the page can be navigated by region', () => {
    renderDashboard();
    const sectionHeadings = screen
      .getAllByRole('heading', { level: 2 })
      .map((h) => h.textContent?.trim() ?? '');

    // The seven card titles. Named individually so a section losing its
    // heading fails by name rather than by a count nobody can interpret.
    for (const title of [
      /live equity curve/i,
      /open positions/i,
      /active signals/i,
      /market regime/i,
      /risk snapshot/i,
      /ml model accuracy/i,
      /quick navigation/i,
    ]) {
      expect(sectionHeadings.some((t) => title.test(t))).toBe(true);
    }
  });

  it('does not skip a level between the page title and its sections', () => {
    renderDashboard();
    const levels = screen
      .getAllByRole('heading')
      .map((h) => Number(h.tagName.slice(1)))
      .sort((a, b) => a - b);

    expect(levels[0]).toBe(1);
    // Every step down the outline is at most one level; a jump from h1 to h3
    // reads to a screen reader as a missing section.
    const steps = levels.slice(1).map((level, i) => level - (levels[i] as number));
    expect(steps.every((step) => step <= 1)).toBe(true);
  });
});

describe('Dashboard metrics drill through — F187', () => {
  beforeEach(() => vi.clearAllMocks());

  it('makes each headline figure a link to the page that explains it', () => {
    renderDashboard();
    // The accessible name carries the label, the value and the destination, so
    // a screen-reader user knows what opening it will answer.
    const balance = screen.getByRole('link', { name: /balance:.*open wallet/i });
    expect(balance).toHaveAttribute('href', '/wallet');

    const winRate = screen.getByRole('link', { name: /win rate:.*open the trades behind it/i });
    expect(winRate).toHaveAttribute('href', '/journal');
  });

  it('keeps the drill-through targets large enough to hit', () => {
    renderDashboard();
    // The tile now carries two affordances (F-35): the body answers in place and keeps the
    // 44px target, and the door link in its corner keeps the WCAG 2.2 minimum of 24px. The
    // assertion is stated for both, because a repair that quietly shrank the door to a
    // few pixels would pass every other test in this file.
    const answer = screen.getByRole('button', { name: /^balance:/i });
    expect(answer.className).toMatch(/min-h-\[44px\]/);

    const door = screen.getByRole('link', { name: /balance:/i });
    expect(door.className).toMatch(/figure-door-link/);
    expect(css()).toMatch(/\.figure-door-link\s*\{[^}]*min-height:\s*24px/);
  });

  /**
   * The command strip's figures, second half of F187.
   *
   * The tile row drills through; the strip above it — the figures the page calls the
   * ones the account lives by — rendered six numbers with nowhere to go. That is the
   * same defect the register had already called fixed, one component over, which is why
   * this assertion resolves each figure *by accessible name* out of the rendered DOM:
   * counting `to=` in one file is what missed it.
   */
  it('makes each command-strip figure a link to the page that explains it', () => {
    renderDashboard();

    // Exact product labels, all six destinations. Checking only the three original
    // links left the other half of the strip untested when its labels changed.
    for (const [name, href] of [
      [/^equity:.*open the balance/i, '/wallet'],
      [/^daily p&l:.*open the trades behind the day/i, '/journal'],
      [/^max dd.*open the drawdown curve/i, '/performance'],
      [/^open trades:.*open the open tickets/i, '/trade'],
      [/^net exposure:.*open how the book is positioned/i, '/portfolio'],
      [/^unrealised:.*open each position marked to market/i, '/portfolio'],
    ] as const) {
      expect(screen.getByRole('link', { name })).toHaveAttribute('href', href);
    }
  });

  it('renders the lead, money and statistical weights on the actual figures', () => {
    renderDashboard();
    // Queried as the control the reader now operates — the disclosure — because the tier and
    // the sizes belong to the figure itself; the door beside it carries only its arrow.
    const equity = screen.getByRole('button', { name: /^equity:/i });
    const daily = screen.getByRole('button', { name: /^daily p&l:/i });
    const count = screen.getByRole('button', { name: /^open trades:/i });
    expect(equity).toHaveAttribute('data-tier', '1');
    expect(daily).toHaveAttribute('data-tier', '2');
    expect(count).toHaveAttribute('data-tier', '3');
    // A model table is not visual proof: assert the DOM consumes its sizes, too.
    expect(equity.children[1]).toHaveStyle({ fontSize: 'var(--fs-title)', fontWeight: '700' });
    expect(daily.children[1]).toHaveStyle({ fontSize: 'var(--fs-value)' });
    expect(count.children[1]).toHaveStyle({ fontSize: 'var(--fs-value)', color: 'var(--text)' });
  });

  it('keeps the strip controls hittable and keyboard-reachable', () => {
    renderDashboard();
    const equity = screen.getByRole('button', { name: /equity:/i });
    expect(equity.className).toMatch(/min-h-\[44px\]/);
    // A native <button> is focusable and operable from the keyboard without a tabIndex;
    // assert the element type, because a <div onClick> would pass every other assertion
    // here and be unreachable — the same standard this file has always applied.
    expect(equity.tagName).toBe('BUTTON');
    expect(equity).toHaveAttribute('title');
    expect(equity).toHaveAttribute('aria-expanded');

    // …and the door is still an anchor with an href, not an onClick.
    const door = screen.getByRole('link', { name: /equity:/i });
    expect(door.tagName).toBe('A');
    expect(door).toHaveAttribute('href');
  });
});
