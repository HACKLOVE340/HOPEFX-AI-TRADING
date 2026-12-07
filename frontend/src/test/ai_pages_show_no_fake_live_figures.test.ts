/**
 * The AI command centre printed figures nothing measured - "GC JUN26 2,381.40",
 * "DRIFT 0.18σ", "1.84 R", "8.6%" - beside LIVE / READY badges. This file does
 * two jobs:
 *
 *  1. behaviour: lib/aiIntelligenceLive.ts answers with a value or an explicit
 *     unavailable state, never a placeholder;
 *  2. a static checker: a known-fake literal reappearing on an AI page fails.
 *
 * Clearly labelled demo content (hub/presenceDemo.ts, "demo evidence - not
 * live") is exempt and must keep its label.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import {
  UNAVAILABLE, driftValue, marketDataControl, modelEvidenceControl, readQuote,
  riskPolicyControl, spotQuoteValue, walkForwardScorecard,
} from '../lib/aiIntelligenceLive';

const SRC = join(__dirname, '..');

/** Literal strings that were hard-coded as if live. Add to this list, never remove. */
const KNOWN_FAKES: Array<[string, string]> = [
  ['GC JUN26 2,381.40', '2,381.40'],
  ['XAUUSD spot 2,379.88', '2,379.88'],
  ['rollover countdown', 'rollover 11d'],
  ['drift badge', 'DRIFT 0.18σ'],
  ['leakage verdict', 'LEAKAGE CHECK PASS'],
  ['walk-forward score', "'1.84 R'"],
  ['max drawdown', "'8.6%'"],
  ['expectancy', "'+0.42R'"],
  ['slippage', "'0.13R'"],
  ['approval quorum', '2 of 2 required'],
  ['consensus badge', 'MODEL CONSENSUS 82%'],
  ['forecast series', '[42, 38, 44, 41'],
  ['freshness', 'fresh · 1.2s'],
  ['data age', 'data 1.2s ago'],
  ['pending approvals', "'2 pending'"],
  ['settlement id', 'TRD-20418'],
  ['settlement id', 'FUT-0097'],
  ['live ticks badge', '>LIVE TICKS<'],
  ['strategy count', '5 selected'],
  ['unmeasured channel claim', '>secure channel<'],
  ['unmeasured execution mode', '>paper execution<'],
];

function aiPageFiles(): string[] {
  const out: string[] = [];
  const walk = (dir: string, keep: (name: string) => boolean) => {
    for (const e of readdirSync(join(SRC, dir), { withFileTypes: true })) {
      if (e.isFile() && /\.(tsx?)$/.test(e.name) && keep(e.name)) out.push(join(dir, e.name));
    }
  };
  walk('pages', (n) => /^(AI|AICore|Intelligence)/.test(n));
  walk('components/ai', () => true);
  walk('components/intelligence', () => true);
  walk('hub', (n) => n !== 'presenceDemo.ts'); // labelled demo harness
  walk('hub/presence', () => true);
  return out;
}

describe('static checker: no known-fake literal on an AI page', () => {
  const files = aiPageFiles();
  it('actually scans the pages (a checker that scans nothing agrees with everything)', () => {
    expect(files).toContain(join('pages', 'AIIntelligence.tsx'));
    expect(files.length).toBeGreaterThan(20);
  });
  for (const [what, literal] of KNOWN_FAKES) {
    it(`${what} (${literal}) is absent`, () => {
      const offenders = files.filter((f) => readFileSync(join(SRC, f), 'utf8').includes(literal));
      expect(offenders).toEqual([]);
    });
  }
  it('the demo harness stays labelled', () => {
    expect(readFileSync(join(SRC, 'hub', 'presenceDemo.ts'), 'utf8')).toContain('demo evidence — not live');
  });
});

describe('quotes', () => {
  const prices = { XAUUSD: { bid: 2379.5, ask: 2380.1, last: 2379.8, source: 'NuclearStreamer:x', market_live: true, paper_only: false, stale: false, age_s: 0.8 } };
  it('reads a live quote and labels it live', () => {
    const v = spotQuoteValue(readQuote(prices, 'XAUUSD'));
    expect(v.measured).toBe(true);
    expect(v.text).toBe('2,379.80');
    expect(v.tone).toBe('green');
    expect(v.detail).toContain('live');
  });
  it('a paper reference is never green or "live"', () => {
    const v = spotQuoteValue(readQuote({ XAUUSD: { ...prices.XAUUSD, paper_only: true, market_live: false, stale: false } }, 'XAUUSD'));
    expect(v.tone).toBe('amber');
    expect(v.detail).toContain('paper reference');
  });
  it('a missing, zero or malformed quote is Unavailable, not a number', () => {
    for (const p of [undefined, {}, { XAUUSD: { bid: 0, ask: 0 } }, { XAUUSD: { bid: 'x', ask: 1 } }]) {
      const v = spotQuoteValue(readQuote(p, 'XAUUSD'));
      expect(v.text).toBe(UNAVAILABLE);
      expect(v.measured).toBe(false);
    }
  });
  it('market-data control reports the real age, and unavailable when the source failed', () => {
    expect(marketDataControl(readQuote(prices, 'XAUUSD'), 'ready').text).toBe('fresh · 0.8s old');
    expect(marketDataControl(null, 'degraded').text).toBe(UNAVAILABLE);
    expect(marketDataControl(readQuote({ XAUUSD: { ...prices.XAUUSD, stale: true } }, 'XAUUSD'), 'ready').tone).toBe('amber');
  });
});

describe('drift', () => {
  it('shows the measured z, flagged against the server threshold', () => {
    expect(driftValue({ available: true, drift_z_max: 1.234, drift_z_threshold: 4, drift_detected: false })).toMatchObject({ text: '1.23σ', tone: 'green', measured: true });
    expect(driftValue({ available: true, drift_z_max: 4.5, drift_z_threshold: 4, drift_detected: true }).tone).toBe('red');
  });
  it('an exact zero is the server default before the window fills - not a reading', () => {
    expect(driftValue({ available: true, drift_z_max: 0, drift_z_threshold: 4 }).text).toBe(UNAVAILABLE);
  });
  it('unavailable when the engine reports nothing', () => {
    expect(driftValue({ available: false, drift_z_max: 0 }).text).toBe(UNAVAILABLE);
    expect(driftValue(undefined).text).toBe(UNAVAILABLE);
  });
});

describe('risk and model controls', () => {
  it('risk snapshot with available:false is not a measurement (its zeros are not readings)', () => {
    expect(riskPolicyControl({ available: false, reason: 'no broker' }, 'ready')).toMatchObject({ text: UNAVAILABLE, measured: false });
    expect(riskPolicyControl({ available: true, kill_switch: true }, 'ready').tone).toBe('red');
    expect(riskPolicyControl({ available: true, kill_switch: false }, 'ready').tone).toBe('green');
  });
  it('model evidence follows the health payload, never a constant "complete"', () => {
    expect(modelEvidenceControl({ status: 'degraded', model_loaded: true }, 'ready').tone).toBe('amber');
    expect(modelEvidenceControl({ status: 'ok', model_loaded: false }, 'ready').tone).toBe('red');
    expect(modelEvidenceControl(undefined, 'degraded').text).toBe(UNAVAILABLE);
  });
});

describe('walk-forward scorecard', () => {
  it('with no completed run every row is Unavailable', () => {
    for (const payload of [undefined, { results: [] }, { results: [{ status: 'running' }] }]) {
      const rows = walkForwardScorecard(payload);
      expect(rows.length).toBeGreaterThan(0);
      expect(rows.every((r) => r.value.text === UNAVAILABLE && !r.value.measured)).toBe(true);
    }
  });
  it('reads the stored summary, not a constant', () => {
    const rows = walkForwardScorecard({ results: [{ status: 'completed', created_at: '2026-11-01', summary: { avg_test_sharpe: 0.37, avg_test_return_pct: -1.2, folds_completed: 4, folds_failed: 1 }, folds: [{ test_max_dd: 3.2 }, { test_max_dd: -7.9 }, { error: 'x' }] }] });
    const by = Object.fromEntries(rows.map((r) => [r.name, r.value]));
    expect(by['Walk-forward OOS Sharpe']!.text).toBe('0.37');
    expect(by['Walk-forward OOS return']).toMatchObject({ text: '-1.20%', tone: 'red' });
    expect(by['Worst fold max drawdown']!.text).toBe('7.9%');
    expect(by['Folds completed']!.text).toBe('4 (1 failed)');
  });
});
