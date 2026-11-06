/**
 * The AI Core presence is connected to the operator's AI budget and to the
 * measured risk headroom, and the Spend tab keeps its headroom card.
 *
 * Found by audit: commit e449d95 removed the "Your headroom" card from the Spend
 * tab, and the presence did not show budget exhaustion, which that commit listed
 * as a known gap. These tests keep both connected.
 */

import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { budgetAlert } from '../components/ai/PresencePanel';
import { PresencePicture } from '../hub/PresencePicture';
import { derivePresence, type Presence, type PresenceInputs } from '../hub/presence';

const root = resolve(__dirname, '..');
const read = (rel: string) => readFileSync(resolve(root, rel), 'utf8');

function inputs(over: Partial<PresenceInputs> = {}): PresenceInputs {
  return {
    wsStatus: 'connected',
    feedStale: false,
    micOpen: false,
    speaking: false,
    jobsRunning: 0,
    jobsQueued: 0,
    riskHeadroom: null,
    alert: null,
    providersReachable: null,
    ...over,
  };
}

function presence(over: Partial<Presence> = {}): Presence {
  return {
    state: 'idle',
    reason: 'Nothing needs you right now.',
    tone: 'ok',
    intensity: 0.4,
    riskHeadroom: null,
    headroomKnown: false,
    ...over,
  };
}

describe('budgetAlert — exhaustion is shown, not only refused on the server', () => {
  it('is an interrupting alert when the measured headroom is spent', () => {
    expect(budgetAlert({ headroomUsd: 0, ceilingUsd: 25 })?.severity).toBe('high');
    expect(budgetAlert({ headroomUsd: -1.5, ceilingUsd: 25 })?.severity).toBe('high');
  });

  it('is absent while headroom remains, and when the reading is unknown', () => {
    expect(budgetAlert({ headroomUsd: 23.75, ceilingUsd: 25 })).toBeNull();
    expect(budgetAlert(null)).toBeNull();
    expect(budgetAlert(undefined)).toBeNull();
    expect(budgetAlert({ headroomUsd: Number.NaN, ceilingUsd: 25 })).toBeNull();
  });

  it('drives the presence into an alerting state with the budget reason', () => {
    const alert = budgetAlert({ headroomUsd: 0, ceilingUsd: 25 });
    const p = derivePresence(inputs({ alert }));
    expect(p.state).toBe('alerting');
    expect(p.reason).toMatch(/AI budget is spent/);
  });
});

describe('PresencePicture — the AI budget line is live and honest', () => {
  it('shows the measured headroom against the ceiling', () => {
    render(<PresencePicture presence={presence()} onOpen={() => {}} aiBudget={{ headroomUsd: 23.75, ceilingUsd: 25 }} />);
    expect(screen.getByText('AI budget: $23.75 left of $25.00 this month')).toBeTruthy();
  });

  it('shows nothing when the ceiling was not measured', () => {
    const { container } = render(<PresencePicture presence={presence()} onOpen={() => {}} aiBudget={{ headroomUsd: 0, ceilingUsd: 0 }} />);
    expect(container.querySelector('.ppic-budget')).toBeNull();
  });

  it('shows nothing before the budget has loaded', () => {
    const { container } = render(<PresencePicture presence={presence()} onOpen={() => {}} aiBudget={null} />);
    expect(container.querySelector('.ppic-budget')).toBeNull();
  });
});

describe('the connections stay in place', () => {
  it('the Spend tab keeps the "Your headroom" card beside "Your spend"', () => {
    const src = read('pages/AICore.tsx');
    expect(src).toContain('name="Your headroom"');
    expect(src).toContain('value={`$${budget.data.headroom_usd.toFixed(2)}`}');
    const spend = src.indexOf('name="Your spend"');
    const headroom = src.indexOf('name="Your headroom"');
    expect(spend).toBeGreaterThan(-1);
    expect(headroom).toBeGreaterThan(spend);
  });

  it('AI Core passes the measured budget into the presence', () => {
    const src = read('pages/AICore.tsx');
    expect(src).toMatch(/aiBudget=\{budget\.data \?/);
  });

  it('the global presence reads the measured prop-firm headroom when the feed has none', () => {
    const src = read('hub/PresenceAnywhereMount.tsx');
    expect(src).toContain("import { usePresenceRiskHeadroom } from './usePresenceRisk';");
    expect(src).toContain('riskHeadroom: sources.riskHeadroom ?? measuredHeadroom');
  });
});
