/**
 * A checkout page may not present a compiled-in price as the catalogue's.
 *
 * `CryptoCheckout` keeps `FALLBACK_PLANS` so the page still renders when `/api/billing/plans`
 * fails — and it already warns the customer that those prices may be out of date. The board must
 * carry the same warning: a failed catalogue is a failure with the fallback named, an unavailable
 * crypto rate is a failure (amounts cannot be calculated), and the card-provider answer is its own
 * record. The three were previously either swallowed (`catch(() => {})`) or collapsed into the
 * derived numbers the page displays.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { markExchangeEnd, markExchangeStart, resetExchangeLedger } from '../hub/spatial/provenance';
import { drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { checkoutBoardConfig } from '../pages/CryptoCheckout';

function record(endpoint: string, data: unknown, status = 200): void {
  const config = { method: 'get', url: endpoint.replace(/^\/api/, ''), baseURL: '/api' };
  markExchangeStart(config, 1_000);
  markExchangeEnd(config, { status, data, headers: { 'content-type': 'application/json' } }, status >= 400 ? new Error('x') : undefined, 1_040);
}
const find = (node: DrillNode, id: string): DrillNode | null => {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const hit = find(child, id);
    if (hit) return hit;
  }
  return null;
};
const text = (node: DrillNode): string =>
  [node.title, node.subtitle ?? '', ...(node.fields ?? []).map((f) => `${f.label}=${String(f.value)}`), ...(node.children ?? []).map(text)]
    .join(' | ');

const PLANS = { plans: [{ id: 'starter', name: 'Starter', price_usd_monthly: 18 }] };
const RATES = { rates: { USDT: { usd_per_coin: 1 } }, source: 'live' };
const PROVIDER = { enabled: false, note: 'Set FLUTTERWAVE_SECRET_KEY to enable live payments.' };

beforeEach(() => resetExchangeLedger());

const build = (over: Partial<Parameters<typeof checkoutBoardConfig>[0]> = {}) => checkoutBoardConfig({
  catalogue: PLANS, catalogueLoading: false, catalogueError: null,
  rates: RATES, ratesError: null,
  flutterwave: PROVIDER, flutterwaveError: null,
  ...over,
});

describe('the checkout board reads the three answers the page charges from', () => {
  it('names the catalogue, the rates and the provider — and nothing else', () => {
    expect(build().sources.map((s) => s.endpoint)).toEqual([
      '/api/billing/plans',
      '/api/payments/crypto/rates',
      '/api/billing/payments/flutterwave/status',
    ]);
  });

  it('opens the catalogue to the price the server sent', () => {
    record('/api/billing/plans', PLANS);
    const node = find(drillFromAuto(build()), 'auto:checkout:catalogue');
    expect(text(node!)).toContain('price_usd_monthly');
    expect(text(node!)).toContain('18');
  });
});

describe('the board refuses to launder a fallback', () => {
  it('marks a failed catalogue as a failure, names the fallback, and shows no price as measured', () => {
    const config = build({ catalogue: null, catalogueError: 'Live pricing is unavailable' });
    const node = find(drillFromAuto(config), 'auto:checkout:catalogue');
    expect(node?.kind).toBe('risk');
    expect(text(node!)).toContain('read failed');
    expect(text(node!)).toContain('compiled-in fallback');
    expect(text(node!)).not.toContain('price_usd_monthly=18');
  });

  it('keeps an unavailable crypto rate a failure instead of a zero amount', () => {
    const config = build({ rates: null, ratesError: 'Live rates unavailable — crypto amounts cannot be calculated.' });
    const node = find(drillFromAuto(config), 'auto:checkout:rates');
    expect(node?.kind).toBe('risk');
    expect(text(node!)).toContain('Live rates unavailable');
    expect(text(node!)).not.toContain('usd_per_coin=0');
  });

  it('reports a provider read that never answered, rather than a disabled provider', () => {
    const config = build({ flutterwave: null, flutterwaveError: 'the payment-provider read did not answer' });
    const node = find(drillFromAuto(config), 'auto:checkout:provider');
    expect(node?.kind).toBe('risk');
    expect(text(node!)).toContain('read failed');
    expect(text(node!)).not.toContain('enabled=false');
  });

  it('passes the provider’s own note through when it did answer', () => {
    record('/api/billing/payments/flutterwave/status', PROVIDER);
    const node = find(drillFromAuto(build()), 'auto:checkout:provider');
    expect(text(node!)).toContain('FLUTTERWAVE_SECRET_KEY');
  });
});
