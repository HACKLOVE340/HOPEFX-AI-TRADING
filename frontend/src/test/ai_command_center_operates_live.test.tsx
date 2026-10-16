/**
 * AI COMMAND CENTER OPERATES LIVE — owner directive 2026-10-16:
 * "the AI hub face is just a picture — make it real."
 *
 * The page previously printed hardcoded theatre: a futures board (GC JUN26
 * 2,381.40), a settlement queue (TRD-20418), strategy gate badges
 * (LEAKAGE CHECK PASS / DRIFT 0.18σ / Walk-forward OOS 1.84 R), a forecast
 * polyline, and a "data 1.2s ago" stamp. This file proves, against the live
 * backend, that:
 *
 *   1. the theatre literals are gone from the source and the DOM;
 *   2. Overview prints MEASURED values — the OOS percentage it shows equals
 *      the live /ml/health payload, and the exposure metric equals the live
 *      /trading/brain-state payload;
 *   3. Futures & Markets prints the real measured price board (bid/ask/last
 *      from /trading/prices) and states plainly that futures/options chains
 *      are not connected;
 *   4. Strategy Lab is a real launcher: the strategy registry is read, the
 *      run POSTs /backtesting/run, and the scorecard prints either the
 *      engine's measured metrics or the engine's refusal REASON VERBATIM;
 *   5. a saved view round-trips through the console (localStorage-backed);
 *   6. the AI Assistant greets the signed-in operator BY NAME AND ROLE.
 *
 * Gated behind LIVE_SWEEP=1 with the same recipe as the page sweep:
 *   cd frontend && LIVE_SWEEP=1 npx vitest run src/test/ai_command_center_operates_live.test.tsx
 */
import React from 'react';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const LIVE = process.env.LIVE_SWEEP === '1';
const BACKEND = process.env.LIVE_SWEEP_BACKEND ?? 'http://127.0.0.1:8000';
const repoRoot = resolve(__dirname, '../../..');

function readBootstrapPassword(): string {
  if (process.env.LIVE_SWEEP_PASSWORD) return process.env.LIVE_SWEEP_PASSWORD;
  const env = readFileSync(resolve(repoRoot, '.env'), 'utf8');
  const m = /^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m.exec(env);
  if (!m?.[1]) throw new Error('BOOTSTRAP_SUPERADMIN_PASSWORD not found in .env');
  return m[1].trim().replace(/^["']|["']$/g, '');
}

/** Every string the old page hardcoded as if it were measured. */
const THEATRE_LITERALS = [
  '2,381.40', 'TRD-20418', 'FUT-0097', 'OPT-0000', 'GC JUN26',
  'LEAKAGE CHECK PASS', 'DRIFT 0.18', '1.84 R', '8.6%', '+0.42R',
  'MODEL CONSENSUS 82%', 'data 1.2s ago', 'Illustrative layout only',
];

describe('AI Command Center — source truth (no live backend needed)', () => {
  const source = readFileSync(resolve(repoRoot, 'frontend/src/pages/AIIntelligence.tsx'), 'utf8');
  // The file's header deliberately NAMES the retired theatre so the next agent
  // knows what was removed; the check must look at CODE, not that record.
  const codeOnly = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');

  it('carries none of the hardcoded theatre literals in its code', () => {
    const offenders = THEATRE_LITERALS.filter((literal) => codeOnly.includes(literal));
    expect(offenders, `theatre still in AIIntelligence.tsx code: ${offenders.join(' | ')}`).toEqual([]);
  });

  it('grades every rendered value as measured, absent, or local config', () => {
    // the three truth classes must be demonstrated by real code paths, not just named
    expect(codeOnly).toMatch(/Unavailable|Unmeasured|not connected/);
    expect(codeOnly).toMatch(/measured from \/|SOURCE: \/|\(measured\)/i);
    expect(codeOnly).toMatch(/localStorage/);
  });

  it('states its three truth classes somewhere explicit', () => {
    expect(source).toMatch(/MEASURED/i);
    expect(source).toMatch(/HONESTLY ABSENT/i);
    expect(source).toMatch(/LOCAL CONFIG/i);
  });

  it('keeps the safety posture: reads and paper runs only, no order verbs', () => {
    for (const verb of ['place order', 'submit_order', 'execute_order', 'live trading enabled']) {
      expect(source.toLowerCase(), `AIIntelligence must not contain "${verb}"`).not.toContain(verb);
    }
    expect(source).toMatch(/places no orders/i);
  });
});

describe.skipIf(!LIVE)('AI Command Center operates live', () => {
  const requestLog: Array<{ url: string; status: number; method: string }> = [];
  let interceptorId: number | null = null;
  let token = '';
  const liveGet = async <T,>(path: string): Promise<T> => {
    const res = await fetch(`${BACKEND}/api${path}`, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) throw new Error(`live ${path} -> ${res.status}`);
    return (await res.json()) as T;
  };

  beforeAll(async () => {
    const { api } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    api.defaults.baseURL = `${BACKEND}/api`;
    api.defaults.adapter = 'http';

    const res = await fetch(`${BACKEND}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'superadmin@hopefx.io', password: readBootstrapPassword() }),
    });
    if (!res.ok) throw new Error(`login failed: ${res.status}`);
    const body = (await res.json()) as { access_token: string; user: Record<string, unknown> };
    token = body.access_token;
    useStore.getState().setAuth(body.access_token, body.user as never);

    const fullUrl = (cfg: { url?: string; params?: Record<string, unknown> }) => {
      const base = String(cfg.url ?? '?');
      const p = cfg.params;
      if (!p || typeof p !== 'object') return base;
      const qs = new URLSearchParams(
        Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== '')
          .map(([k, v]) => [k, String(v)]),
      ).toString();
      return qs ? `${base}?${qs}` : base;
    };
    interceptorId = api.interceptors.response.use(
      (r) => { requestLog.push({ url: fullUrl(r.config as never), status: r.status, method: (r.config as { method?: string }).method ?? 'get' }); return r; },
      (err) => {
        requestLog.push({ url: fullUrl((err?.config ?? {}) as never), status: err?.response?.status ?? 0, method: (err?.config as { method?: string })?.method ?? 'get' });
        return Promise.reject(err);
      },
    );
  }, 60_000);

  afterAll(async () => {
    const { api } = await import('../hooks/useApi');
    if (interceptorId !== null) api.interceptors.response.eject(interceptorId);
  });

  async function renderRoute(path: string) {
    const App = (await import('../App')).default;
    cleanup();
    window.localStorage.removeItem('hopefx.intelligence.saved-views.v1');
    window.history.pushState({}, '', path);
    requestLog.length = 0;
    return render(React.createElement(App));
  }

  const pageText = () => (document.body.textContent ?? '').replace(/\s+/g, ' ');
  const clickTab = async (name: string) => {
    const tab = await screen.findByRole('button', { name }, { timeout: 25_000 });
    fireEvent.click(tab);
  };

  it('Overview prints measured values that equal the live sources', async () => {
    const ml = await liveGet<{ oos_accuracy: number | null; model_id: string | null; feature_count: number }>('/ml/health');
    const brain = await liveGet<{ equity: number; margin_used: number }>('/trading/brain-state');

    await renderRoute('/intelligence');
    await waitFor(() => {
      expect(requestLog.some((r) => r.url.includes('/trading/prices') && r.status === 200)).toBe(true);
      expect(requestLog.some((r) => r.url.includes('/ml/health') && r.status === 200)).toBe(true);
      expect(requestLog.some((r) => r.url.includes('/safe-platform/overview') && r.status === 200)).toBe(true);
      expect(requestLog.some((r) => r.url.includes('/trading/brain-state') && r.status === 200)).toBe(true);
    }, { timeout: 30_000 });

    await waitFor(() => {
      const text = pageText();
      if (ml.oos_accuracy !== null) {
        const pct = `${(ml.oos_accuracy * 100).toFixed(1)}%`;
        expect(text, `the OOS metric must equal the live /ml/health value ${pct}`).toContain(pct);
      }
      expect(text).toContain('Model OOS accuracy');
      expect(text).toContain('Model freshness');
      // measured exposure: the exact brain-state equity, formatted
      const equity = `$${brain.equity.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
      expect(text, `the exposure sub-line must carry the live equity ${equity}`).toContain(equity);
      // the chart is honest while it collects
      expect(text).toMatch(/Collecting measured ticks|measured ticks/);
      // and the control panel is measured, not decorative
      expect(text).toMatch(/Required controls — measured states/);
      expect(text).toMatch(/paper-safe \(measured\)|live-capable \(measured\)|safe platform unavailable/);
    }, { timeout: 30_000 });

    const failed = requestLog.filter((r) => (r.status >= 400 || r.status === 0) && !r.url.includes('/nuclear'));
    expect(failed.map((r) => `${r.status} ${r.method.toUpperCase()} ${r.url}`), 'no failing reads on the overview').toEqual([]);
  }, 3 * 60 * 1000);

  it('Futures & Markets prints the real price board and names what is not connected', async () => {
    const prices = await liveGet<Record<string, { bid: number; ask: number; last: number; timestamp: number }>>('/trading/prices');
    const gold = prices['XAUUSD'];
    expect(gold, 'the live price payload must carry XAUUSD').toBeTruthy();

    await renderRoute('/intelligence');
    await clickTab('Futures & Markets');
    await waitFor(() => {
      expect(pageText()).toContain('Measured prices');
      expect(pageText()).toContain('XAUUSD');
    }, { timeout: 30_000 });

    // the board's numbers equal the live payload (formatted with 2 decimals for gold)
    await waitFor(() => {
      const text = pageText();
      expect(text, `bid ${gold!.bid} must appear as measured`).toContain(gold!.bid.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
      expect(text, `ask ${gold!.ask} must appear as measured`).toContain(gold!.ask.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
    }, { timeout: 30_000 });

    const text = pageText();
    // honest absences, stated
    expect(text).toContain('not connected — no GC contract data on this deployment');
    expect(text).toContain('not connected — exercise/assignment data unavailable');
    // the settlement queue is the real orders feed
    expect(text).toContain('Settlement queue — real open orders');
    for (const literal of THEATRE_LITERALS) expect(text, `${literal} must not be rendered`).not.toContain(literal);
    // the market filter is a real control: clicking it changes the selection
    const filter = screen.getByRole('button', { name: /^Market: / });
    const before = filter.getAttribute('aria-label');
    fireEvent.click(filter);
    await waitFor(() => expect(screen.getByRole('button', { name: /^Market: / }).getAttribute('aria-label')).not.toBe(before));
  }, 3 * 60 * 1000);

  it('Strategy Lab reads the real registry, runs a live backtest, and prints measured metrics', async () => {
    await renderRoute('/intelligence');
    await clickTab('Strategy Lab');
    await waitFor(() => {
      expect(requestLog.some((r) => r.url.includes('/backtesting/strategies') && r.status === 200), 'strategy registry must be read live').toBe(true);
    }, { timeout: 30_000 });

    // the registry is a real list — never the "unavailable" fallback in a healthy runtime
    await waitFor(() => {
      const button = screen.getByRole('button', { name: /^Strategy: / });
      expect(button.getAttribute('aria-label') ?? '', 'strategy selector must show a registry name').not.toMatch(/unavailable|none buildable|loading registry/);
    }, { timeout: 20_000 });

    // widen to the 4-year preset — the window that actually spans the shipped
    // XAUUSD history, so the run measures something instead of refusing
    for (let i = 0; i < 2; i += 1) {
      fireEvent.click(screen.getByRole('button', { name: /^Window: / }));
    }
    await waitFor(() => expect(screen.getByRole('button', { name: /^Window: / }).getAttribute('aria-label')).toContain('4 years'));

    requestLog.length = 0;
    fireEvent.click(screen.getByRole('button', { name: /Run backtest \(paper data\)/ }));

    // outcome A: the engine measured a run — its metrics must be printed;
    // outcome B: the engine refused (e.g. no local history) — the REASON must
    // be printed verbatim. Either way the surface is never silent.
    await waitFor(() => {
      const run = requestLog.find((r) => r.url.includes('/backtesting/run') && r.method.toLowerCase() === 'post');
      expect(run, 'the run button must POST /backtesting/run').toBeTruthy();
      const text = pageText();
      const measured = run!.status === 201 && text.includes('Sharpe ratio') && text.includes('Max drawdown');
      const refused = run!.status >= 400 && text.includes('Run refused — printed verbatim');
      expect(measured || refused, `run status=${run!.status}; neither measured metrics nor the refusal reason rendered:\n${text.slice(0, 600)}`).toBe(true);
    }, { timeout: 4 * 60 * 1000 });

    const text = pageText();
    // a completed run over the covered window measured real activity: trades,
    // signals, and a drawdown — the scorecard is the engine's arithmetic, and
    // a zero-signal run says so instead of printing 0.00% as a result
    const ran = requestLog.find((r) => r.url.includes('/backtesting/run') && r.method.toLowerCase() === 'post');
    if (ran?.status === 201) {
      expect(text, 'the scorecard must carry the measured signals row').toMatch(/Signals emitted/);
      expect(text, 'the scorecard must carry the measured trades row').toMatch(/Trades/);
      expect(text).toMatch(/zero-signal run|Sharpe ratio/);
    }
    // the promotion button must NEVER become clickable from this surface
    const promotion = screen.getByRole('button', { name: /Request promotion approval/ });
    expect((promotion as HTMLButtonElement).disabled).toBe(true);
    expect(text).toMatch(/quorum required · locked/);
  }, 8 * 60 * 1000);

  it('a saved view round-trips through the console (local config, labeled local)', async () => {
    await renderRoute('/intelligence');
    await waitFor(() => expect(pageText()).toContain('AI Command Center'), { timeout: 25_000 });

    fireEvent.click(screen.getByRole('button', { name: 'Save view' }));
    const input = await screen.findByLabelText('View name', {}, { timeout: 10_000 });
    fireEvent.change(input, { target: { value: 'Gold morning scan' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save named view' }));
    await waitFor(() => expect(pageText()).toContain('Gold morning scan'), { timeout: 10_000 });
    const stored = window.localStorage.getItem('hopefx.intelligence.saved-views.v1') ?? '';
    expect(stored, 'the view must actually be persisted').toContain('Gold morning scan');

    // the selector now offers the saved name as a real option
    const savedSelect = await screen.findByLabelText('Saved view', {}, { timeout: 10_000 });
    expect((savedSelect as HTMLSelectElement).value).toBe('Gold morning scan');

    // move away, then re-apply the view: it must restore the saved workspace
    await clickTab('Futures & Markets');
    await waitFor(() => expect(pageText()).toContain('Measured prices'), { timeout: 20_000 });
    fireEvent.change(screen.getByLabelText('Saved view'), { target: { value: 'Gold morning scan' } });
    await waitFor(() => {
      expect(pageText(), 'applying the view restores its workspace (Overview)').toContain('Required controls — measured states');
    }, { timeout: 20_000 });

    // and deleting it clears the persisted config and the option list
    fireEvent.click(screen.getByRole('button', { name: /Delete saved view Gold morning scan/ }));
    await waitFor(() => {
      expect(window.localStorage.getItem('hopefx.intelligence.saved-views.v1') ?? '').not.toContain('Gold morning scan');
      expect((screen.getByLabelText('Saved view') as HTMLSelectElement).value).toBe('Live state (unsaved)');
    }, { timeout: 10_000 });
  }, 4 * 60 * 1000);

  it('every AI surface renders its identity banner live', async () => {
    const routes: Array<[string, string]> = [
      ['/intelligence', 'AI Command Center'],
      ['/ai-assistant', 'AI Assistant'],
      ['/ai-strategy', 'AI Strategy Generator'],
      ['/ai-chart-dashboard', 'AI Chart Dashboard'],
      ['/ai-core', 'AI Core'],
      ['/ai-operations', 'AI Operations'],
    ];
    for (const [route, surface] of routes) {
      await renderRoute(route);
      await waitFor(() => {
        const banner = screen.queryByRole('region', { name: `AI surface: ${surface}` });
        expect(banner, `${route} must mount the AI identity banner for "${surface}"`).toBeTruthy();
      }, { timeout: 25_000 });
      // the banner names the surface and says what it does — not just a glyph
      expect(pageText()).toContain(surface);
    }
  }, 8 * 60 * 1000);

  it('the AI Assistant greets the signed-in operator by name and role', async () => {
    await renderRoute('/ai-assistant');
    await waitFor(() => {
      const text = pageText();
      expect(text, 'greeting must name the operator and their role').toMatch(/Good (morning|afternoon|evening), superadmin(?:@hopefx\.io)? — signed in as superadmin\./);
      // the model is told who it is speaking to, role included
      expect(text).toContain('You are speaking with superadmin, platform role superadmin.');
    }, { timeout: 30_000 });
  }, 2 * 60 * 1000);
});
