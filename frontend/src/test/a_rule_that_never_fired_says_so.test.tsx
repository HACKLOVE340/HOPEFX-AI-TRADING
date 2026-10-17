/**
 * Price alerts: the record is the payload, and a firing without its rule is kept.
 *
 * The page had a form and a list. These tests hold the board's adapter to the same rules the other
 * surfaces follow:
 *
 * 1. The relation drawn is only the one the payload states — a trigger's `alert_id` naming a rule.
 * 2. A rule that never fired says "none recorded"; it does not show a blank or a zero.
 * 3. A firing whose rule was deleted is still shown, and said to be off-board; deleting a rule does
 *    not un-fire it.
 * 4. Depth ends in a value, and pause/resume/delete act on the rule where it is read.
 */
import { describe, expect, it, vi } from 'vitest';
import { drillFromAlerts, sceneFromAlerts, type AlertsActions, type ApiTrigger } from '../hub/spatial/alertsScene';
import type { ApiAlert } from '../hub/spatial/watchScene';
import { measure } from '../hub/spatial/drill';

const rule = (over: Partial<ApiAlert> = {}): ApiAlert => ({
  id: 'ALERT-1',
  name: 'Gold above 3400',
  symbol: 'XAUUSD',
  status: 'active',
  priority: 'high',
  conditions: [{ type: 'price_above', threshold: 3400 }],
  trigger_count: 0,
  last_triggered_at: null,
  notification_channels: ['web'],
  cooldown_minutes: 5,
  ...over,
});

const trigger = (over: Partial<ApiTrigger> = {}): ApiTrigger => ({
  alert_id: 'ALERT-1',
  alert_name: 'Gold above 3400',
  symbol: 'XAUUSD',
  triggered_at: '2026-10-17T08:00:00+00:00',
  trigger_value: 3401.5,
  threshold: 3400,
  condition_type: 'price_above',
  message: 'Gold crossed 3400',
  priority: 'high',
  notify_channels: ['web'],
  ...over,
});

const actions = (): AlertsActions => ({
  pause: vi.fn(async () => {}),
  resume: vi.fn(async () => {}),
  remove: vi.fn(async () => {}),
  canEdit: true,
  whyNot: null,
});

const find = (root: ReturnType<typeof drillFromAlerts>, id: string) => {
  const walk = (node: typeof root): typeof root | undefined => {
    if (node.id === id) return node;
    for (const child of node.children ?? []) {
      const hit = walk(child);
      if (hit) return hit;
    }
    return undefined;
  };
  return walk(root);
};

describe('the scene draws only the relation the payload names', () => {
  it('draws one mark per rule and one satellite per firing', () => {
    const scene = sceneFromAlerts([rule()], [trigger()]);
    expect(scene.nodes).toHaveLength(2);
    expect(scene.edges).toEqual([{ from: 'trigger:ALERT-1@2026-10-17T08:00:00+00:00', to: 'alert:ALERT-1', kind: 'fired' }]);
  });

  it('gives height only to a rule that has fired', () => {
    const quiet = sceneFromAlerts([rule()], []);
    const fired = sceneFromAlerts([rule({ trigger_count: 2 })], [trigger(), trigger({ triggered_at: '2026-10-17T09:00:00+00:00' })]);
    expect(quiet.nodes.find((n) => n.id === 'alert:ALERT-1')?.position.z).toBe(0);
    expect(fired.nodes.find((n) => n.id === 'alert:ALERT-1')?.position.z).toBeGreaterThan(0);
  });

  it('draws no edge for a firing whose rule is gone', () => {
    const scene = sceneFromAlerts([], [trigger({ alert_id: 'DELETED' })]);
    expect(scene.nodes).toHaveLength(1);
    expect(scene.edges).toHaveLength(0);
  });
});

describe('a rule that never fired says so', () => {
  it('names the absence on the firings record', () => {
    const root = drillFromAlerts([rule()], [], actions());
    const firings = find(root, 'alert:ALERT-1:firings');
    expect(firings?.subtitle).toBe('none recorded');
    expect(firings?.leafReason).toContain('recorded no firing');
  });

  it('counts a firing without pretending it is a price claim', () => {
    const root = drillFromAlerts([rule()], [trigger()], actions());
    expect(root.fields?.find((f) => f.key === 'triggers')?.value).toBe(1);
    expect(root.fields?.find((f) => f.key === 'fired_rules')?.value).toBe(1);
  });
});

describe('a firing outlives its rule', () => {
  it('keeps an orphaned firing on the board and counts it', () => {
    const root = drillFromAlerts([], [trigger({ alert_id: 'DELETED' })], actions());
    expect(find(root, 'trigger:DELETED@2026-10-17T08:00:00+00:00')).toBeDefined();
    expect(root.fields?.find((f) => f.key === 'orphans')?.value).toBe(1);
    expect(root.fields?.find((f) => f.key === 'orphans')?.source).toContain('kept');
  });

  it('says the rule is gone rather than hiding the firing', () => {
    const root = drillFromAlerts([], [trigger({ alert_id: 'DELETED' })], actions());
    const firing = find(root, 'trigger:DELETED@2026-10-17T08:00:00+00:00');
    expect(firing?.leafReason).toContain('does not un-fire it');
  });
});

describe('the record is the payload and it acts', () => {
  it('carries threshold, status and channel, and reaches a value node', () => {
    const root = drillFromAlerts([rule()], [], actions());
    const record = find(root, 'alert:ALERT-1');
    expect(record?.fields?.find((f) => f.key === 'status')?.value).toBe('active');
    expect(record?.fields?.find((f) => f.key === 'channels')?.value).toBe('web');
    const value = find(root, 'alert:ALERT-1:condition:0/raw/threshold');
    expect(value?.kind).toBe('value');
    expect(value?.children).toBeUndefined();
    expect(measure(root).depth).toBeGreaterThanOrEqual(6);
  });

  it('pauses an active rule and resumes a paused one', async () => {
    const a = actions();
    await find(drillFromAlerts([rule()], [], a), 'alert:ALERT-1')?.actions?.find((x) => x.id === 'pause')?.run();
    expect(a.pause).toHaveBeenCalledWith('ALERT-1');
    await find(drillFromAlerts([rule({ status: 'paused' })], [], a), 'alert:ALERT-1')?.actions?.find((x) => x.id === 'resume')?.run();
    expect(a.resume).toHaveBeenCalledWith('ALERT-1');
  });

  it('says why an action is unavailable rather than hiding it', () => {
    const readOnly = { ...actions(), canEdit: false, whyNot: 'Your plan cannot edit alerts.' };
    const record = find(drillFromAlerts([rule()], [], readOnly), 'alert:ALERT-1');
    expect(record?.actions?.every((x) => x.disabledReason === 'Your plan cannot edit alerts.')).toBe(true);
  });
});
