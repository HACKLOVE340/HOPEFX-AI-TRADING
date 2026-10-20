/**
 * Guard: the public landing page must not state performance or scarcity
 * figures that nothing in the repo measures. Pricing comes from
 * GET /api/pricing/plans (api/pricing.py) and must not be hard-coded.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const src = readFileSync(resolve(__dirname, '../pages/LandingPage.tsx'), 'utf8');

describe('LandingPage makes no unmeasured claims', () => {
  it.each([
    '99.9%',
    'Uptime SLA',
    '<50ms',
    'Signal latency',
    'Built-in strategies',
    'Limited Elite',
    'Prop trader',
    'kill switch',
    'after 30 days',
    'on all plans',
    'all plans include a 14-day',
  ])('does not contain "%s"', (phrase) => {
    expect(src.toLowerCase()).not.toContain(phrase.toLowerCase());
  });

  it('has no Affiliate Program feature card (footer link to /affiliate is a route, not a claim)', () => {
    expect(src).not.toContain("title: 'Affiliate Program'");
  });

  it('computes the annual monthly equivalent as annual / 12 (matches PricingPage)', () => {
    expect(src).toContain('Math.round(plan.price_usd_annual / 12)');
    expect(src).not.toContain('price_usd_annual / 10');
  });

  it('does not hard-code plan prices (they come from the API)', () => {
    expect(src).not.toMatch(/price_usd_monthly:\s*\d/);
  });
});
