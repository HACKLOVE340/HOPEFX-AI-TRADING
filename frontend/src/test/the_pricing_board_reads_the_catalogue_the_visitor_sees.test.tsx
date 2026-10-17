/**
 * `/pricing` and `/upgrade` are one page — and it now has a board.
 *
 * The page reads a catalogue and an FAQ. Both can fail independently, and the page answers a failed
 * FAQ with a **bundled fallback**. That is the trap this file pins: the board must never present
 * bundled copy as the server's words, and the catalogue it draws must be the one the visitor sees.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { markExchangeEnd, markExchangeStart, resetExchangeLedger } from '../hub/spatial/provenance';
import { drillFromAuto } from '../hub/spatial/autoScene';
import type { DrillNode } from '../hub/spatial/drill';
import { pricingBoardConfig } from '../pages/PricingPage';

function record(endpoint: string, data: unknown, status = 200, durationMs = 25): void {
  const config = { method: 'get', url: endpoint.replace(/^\/api/, ''), baseURL: '/api' };
  markExchangeStart(config, 1_000);
  markExchangeEnd(config, { status, data, headers: { 'content-type': 'application/json' } }, undefined, 1_000 + durationMs);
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

const PLANS = {
  plans: [
    { id: 'free', name: 'Free', price_usd_monthly: 0, price_usd_annual: 0, commission_rate: 0.01, features: { paper_trading: true } },
    { id: 'starter', name: 'Starter', price_usd_monthly: 18, price_usd_annual: 180, commission_rate: 0.008, features: { paper_trading: true } },
  ],
};
const FAQ = [{ question: 'Can I switch plans at any time?', answer: 'Yes.' }];

beforeEach(() => resetExchangeLedger());

describe('the pricing board reads the catalogue the visitor sees', () => {
  it('names the billing cycle that was actually requested', () => {
    const monthly = pricingBoardConfig({ plans: PLANS, plansLoading: false, faq: FAQ, annual: false });
    const annual = pricingBoardConfig({ plans: PLANS, plansLoading: false, faq: FAQ, annual: true });
    expect(monthly.sources[0]?.params).toEqual({ billing_cycle: 'monthly' });
    expect(annual.sources[0]?.params).toEqual({ billing_cycle: 'annual' });
  });

  it('opens a plan to the price the catalogue carries', () => {
    record('/api/pricing/plans', PLANS, 200, 40);
    const node = find(drillFromAuto(pricingBoardConfig({ plans: PLANS, plansLoading: false, faq: FAQ, annual: false })), 'auto:pricing:plans');
    expect(node).not.toBeNull();
    expect(text(node!)).toContain('price_usd_monthly');
    expect(text(node!)).toContain('18');
  });
});

describe('the pricing board will not pass bundled copy off as the server’s answer', () => {
  it('marks a failed FAQ read as a failure and names the fallback', () => {
    const config = pricingBoardConfig({ plans: PLANS, plansLoading: false, faq: null, annual: false });
    const faq = config.sources[1];
    expect(faq?.state).toBe('error');
    expect(faq?.note).toBe('bundled fallback shown on the page, not server copy');
    expect(faq?.payload).toBeNull();
    const node = find(drillFromAuto(config), 'auto:pricing:faq');
    expect(text(node!)).toContain('read failed');
    expect(text(node!)).not.toContain('Can I switch plans');
  });

  it('gives a successful FAQ read its own record at full depth', () => {
    record('/api/pricing/faq', { faq: FAQ }, 200, 12);
    const config = pricingBoardConfig({ plans: PLANS, plansLoading: false, faq: FAQ, annual: false });
    const node = find(drillFromAuto(config), 'auto:pricing:faq');
    expect(text(node!)).toContain('Can I switch plans at any time?');
  });

  it('says a catalogue that has not answered is a failure, not an empty plan list', () => {
    const config = pricingBoardConfig({ plans: null, plansLoading: false, faq: FAQ, annual: false });
    expect(config.sources[0]?.state).toBe('error');
    const node = find(drillFromAuto(config), 'auto:pricing:plans');
    expect(text(node!)).toContain('read failed');
    expect(text(node!)).not.toContain('plans=0');
  });
});
