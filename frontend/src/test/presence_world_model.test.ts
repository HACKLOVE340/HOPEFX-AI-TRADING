/**
 * The presence world's pure model (PORT_PLAN steps 5 to 7): rooms from the
 * department directory and panel text from the adapter's readings.
 *
 * jsdom has no WebGL, so everything the 3D scene draws is decided here, where
 * it can be tested: which rooms exist, where they stand, and what each panel
 * says. A missing value renders "Unavailable: <why>" or "Unmeasured: <why>",
 * never a default figure (directive 50).
 */
import { describe, expect, it } from 'vitest';

import A from './fixtures/ai_core_agents.json';
import D from './fixtures/ai_core_departments.json';
import F from './fixtures/presence_route_fixtures.json';
import { toPanels } from '../hub/presenceAdapter';
import { roomsFromDirectory, ROOM_RING_RADIUS } from '../hub/world/worldLayout';

// The camera looks from +z towards the centre; the character stands at the origin.
import { agentsReading, panelViews, registeredAgentsReading } from '../hub/world/worldPanels';

const now = (iso: string) => Date.parse(iso) + 1000;

describe('rooms come from GET /api/ai-core/departments (real output)', () => {
  const { rooms, all, reason } = roomsFromDirectory(D.ai_core_departments);

  it('draws only the drawable (fully wired) departments, ADR 0037', () => {
    expect(reason).toBeNull();
    expect(rooms.map((r) => r.key)).toEqual(D.ai_core_departments.drawable);
    expect(rooms.length).toBe(13);
  });

  it('lists every department for the text equivalent, with its wiring count', () => {
    expect(all.length).toBe(D.ai_core_departments.departments.length);
    const legal = all.find((r) => r.key === 'legal');
    expect(legal?.drawn).toBe(false);
    expect(legal?.implemented).toBe(1);
    expect(legal?.declared).toBe(6);
  });

  it('places each drawn room on one ring, at distinct positions', () => {
    const keys = new Set(rooms.map((r) => `${r.position[0].toFixed(3)},${r.position[1].toFixed(3)}`));
    expect(keys.size).toBe(rooms.length);
    for (const r of rooms) expect(Math.hypot(r.position[0], r.position[1])).toBeCloseTo(ROOM_RING_RADIUS, 5);
  });

  it('no room stands between the camera and the character (all behind or beside it)', () => {
    for (const r of rooms) {
      const inFront = r.position[1] > 0 && Math.abs(r.position[0]) < 2.5;
      expect(inFront).toBe(false);
    }
  });

  it('a failed or malformed directory draws no room and says why', () => {
    for (const body of [null, {}, { departments: [], drawable: [], error: 'directory_unavailable' }]) {
      const out = roomsFromDirectory(body);
      expect(out.rooms).toEqual([]);
      expect(out.reason).toMatch(/^Unavailable: /);
    }
  });
});

describe('panel text is a measured value or a reason, never a default', () => {
  it('the empty process: presence, learning and risk say why they are empty', () => {
    const P = toPanels({ signals: F.signals_empty_process, chat: F.chat_status_default_environment, notices: { notices: [] } }, now(F.signals_empty_process.observed_at));
    const views = panelViews(P, agentsReading(undefined));
    const byId = Object.fromEntries(views.map((v) => [v.id, v]));
    expect(byId.presence?.text).toMatch(/^Unmeasured: no decision or refusal/);
    expect(byId.learning?.text).toMatch(/^Unmeasured: /);
    expect(byId.risk?.text).toMatch(/^Unmeasured: /);
    expect(byId.refusals?.text).toBe('None recorded in this process');
    expect(byId.route?.text).toMatch(/No model reachable/);
    expect(byId.market?.text).toMatch(/^Unavailable: /);
    expect(byId.agents?.text).toMatch(/^Unavailable: /);
    for (const v of views) expect(v.text).not.toMatch(/^0(\.0+)?%?$/);
  });

  it('measured values are shown with their source', () => {
    const P = toPanels({
      signals: { ...F.signals_one_refusal, risk: F.risk_measured_block },
      chat: F.chat_status_default_environment,
      notices: F.chat_notices_one_amber,
      market: { status: 'measured', value: { symbol: 'XAUUSD', freshness: 'live', live_count: 1, universe_size: 8 } },
    }, now(F.signals_one_refusal.observed_at));
    const views = panelViews(P, agentsReading({ status: 'measured', value: { running: 2, job_pool: { measured: true, running: 2, queued: 1 } } }));
    const byId = Object.fromEntries(views.map((v) => [v.id, v]));
    expect(byId.presence?.text).toMatch(/refusal by risk\.manager/);
    expect(byId.refusals?.text).toBe('1 recorded');
    expect(byId.risk?.text).toBe('40% headroom');
    expect(byId.alerts?.text).toMatch(/1 unseen/);
    expect(byId.market?.text).toMatch(/^XAUUSD/);
    expect(byId.agents?.text).toBe('2 running, 1 queued');
    expect(byId.risk?.source).toBeTruthy();
  });

  it('an unobserved job pool is not an idle one', () => {
    const a = agentsReading({ status: 'measured', value: { running: null, job_pool: { measured: false, reason: 'runner not started' } } });
    expect(a.state).not.toBe('live');
    expect(a.reason).toMatch(/runner not started/);
  });

  it('third-party plugin agents, skill leases and proposals are never panels (directive 50)', () => {
    const P = toPanels({}, Date.now());
    const ids = panelViews(P, agentsReading(undefined)).map((v) => v.id).join(' ');
    expect(ids).not.toMatch(/roster|plugin|skill|lease|proposal/);
  });
});

describe('registered agents come from GET /api/ai-core/agents (real output)', () => {
  it('names the one approved agent the registry holds, never a plugin roster', () => {
    const r = registeredAgentsReading(A.ai_core_agents);
    expect(r.state).toBe('live');
    const P = toPanels({}, Date.now());
    const v = panelViews(P, agentsReading(undefined), r).find((x) => x.id === 'registered');
    expect(v?.text).toBe('1 approved of 1 registered: hopefx.assistant.chat');
  });

  it('an empty registry says what that means, and a missing body is unavailable', () => {
    expect(panelViews(toPanels({}, Date.now()), agentsReading(undefined), registeredAgentsReading({ agents: [], count: 0, approved: 0 }))
      .find((x) => x.id === 'registered')?.text).toBe('No agent is registered, so every named agent is refused');
    const missing = registeredAgentsReading(undefined);
    expect(missing.state).toBe('unavailable');
    expect(missing.reason).toMatch(/^Unavailable: /);
  });
});
