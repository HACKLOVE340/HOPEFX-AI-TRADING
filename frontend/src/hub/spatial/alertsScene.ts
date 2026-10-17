/**
 * alertsScene.ts — price alerts as records that act, not a list with buttons.
 *
 *   /api/alerts/                  the rules this account owns
 *   /api/alerts/history/triggers  the firings the engine recorded
 *
 * The relation drawn is the only one the payload states: a trigger names the `alert_id` that fired, so
 * an edge exists only when a rule with that id is on the board. A trigger whose rule has been deleted is
 * still shown — hiding it would erase the fact that the rule once fired.
 *
 * Depth: alerts → rule → conditions → condition → as recorded → field/value, and rule → as recorded
 * payload. A rule pauses, resumes and deletes where it is read; all three are calls the endpoint confirms.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';
import type { ApiAlert } from './watchScene';

export interface ApiTrigger {
  readonly alert_id?: string;
  readonly alert_name?: string;
  readonly symbol?: string;
  readonly triggered_at?: string;
  readonly trigger_value?: number;
  readonly threshold?: number;
  readonly condition_type?: string;
  readonly message?: string;
  readonly priority?: string;
  readonly notify_channels?: readonly string[];
}

export interface AlertsActions {
  readonly pause: (id: string) => Promise<void>;
  readonly resume: (id: string) => Promise<void>;
  readonly remove: (id: string) => Promise<void>;
  readonly canEdit: boolean;
  readonly whyNot: string | null;
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

const isPaused = (a: ApiAlert): boolean => a.status === 'paused' || a.is_active === false;
const conditionWord = (type?: string): string => (type ?? 'rule').replace(/^price_/, '').replace(/_/g, ' ');

const triggerId = (t: ApiTrigger, index: number): string =>
  `trigger:${t.alert_id ?? 'unknown'}@${t.triggered_at ?? `index-${index}`}`;

export function sceneFromAlerts(
  alerts: readonly ApiAlert[],
  triggers: readonly ApiTrigger[],
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  if (!alerts.length && !triggers.length) return { nodes: [], edges: [] };

  const nodes: SpatialNode[] = alerts.map((alert, index) => {
    const own = triggers.filter((t) => t.alert_id === alert.id).length;
    const paused = isPaused(alert);
    return {
      id: `alert:${alert.id}`,
      label: alert.symbol ?? alert.name ?? alert.id,
      kind: paused ? 'risk' : own > 0 ? 'action' : 'dept',
      position: {
        x: index * 0.9 - (alerts.length - 1) * 0.45,
        y: 0,
        z: Math.min(1, own / 3) * 0.5,
      },
      size: own > 0 ? 14 : 11,
      metric: `${conditionWord(alert.conditions?.[0]?.type)} ${alert.conditions?.[0]?.threshold ?? '—'}${own ? ` · fired ${own}×` : ''}`,
      measured: true,
    };
  });

  // Triggers hang below their rule; an orphan (its rule was deleted) gets its own place and no edge.
  const edges: SpatialEdge[] = [];
  triggers.forEach((trigger, index) => {
    const rule = alerts.find((a) => a.id === trigger.alert_id);
    const baseX = rule
      ? alerts.indexOf(rule) * 0.9 - (alerts.length - 1) * 0.45
      : index * 0.6 - (triggers.length - 1) * 0.3;
    nodes.push({
      id: triggerId(trigger, index),
      label: 'fired',
      kind: 'alert',
      position: { x: baseX + (index % 3) * 0.18 - 0.18, y: -1.4, z: 0.12 },
      size: 6,
      metric: trigger.condition_type ? conditionWord(trigger.condition_type) : 'trigger',
      measured: trigger.trigger_value != null,
    });
    if (rule) edges.push({ from: triggerId(trigger, index), to: `alert:${rule.id}`, kind: 'fired' });
  });

  return { nodes, edges };
}

export function drillFromAlerts(
  alerts: readonly ApiAlert[],
  triggers: readonly ApiTrigger[],
  actions: AlertsActions,
): DrillNode {
  const firedFor = (id: string) => triggers.filter((t) => t.alert_id === id);
  const known = new Set(alerts.map((a) => a.id));
  const orphans = triggers.filter((t) => !t.alert_id || !known.has(t.alert_id));

  const triggerNode = (trigger: ApiTrigger, index: number): DrillNode => ({
    id: triggerId(trigger, index),
    title: trigger.alert_name || trigger.alert_id || 'trigger',
    subtitle: `${trigger.condition_type ? conditionWord(trigger.condition_type) : 'fired'} · ${trigger.triggered_at ?? 'time not recorded'}`,
    kind: 'trigger',
    measured: trigger.trigger_value != null,
    fields: [
      f('alert', 'rule', trigger.alert_id ?? null, { mono: true }),
      f('symbol', 'symbol', trigger.symbol ?? null, { mono: true }),
      f('at', 'fired at', trigger.triggered_at ?? null, { mono: true }),
      f('value', 'price at firing', trigger.trigger_value ?? null, { mono: true }),
      f('threshold', 'threshold', trigger.threshold ?? null, { mono: true }),
      f('condition', 'condition', trigger.condition_type ?? null),
      f('channels', 'announced on', trigger.notify_channels?.length ? trigger.notify_channels.join(', ') : null, {
        source: trigger.notify_channels?.length ? undefined : 'the engine recorded no channel — nothing was sent',
      }),
      f('message', 'message', trigger.message ?? null),
    ],
    children: [payloadTree('as recorded', trigger, `${triggerId(trigger, index)}/raw`)],
    leafReason: known.has(String(trigger.alert_id ?? ''))
      ? 'The rule that fired is still on the board; this is the firing it recorded.'
      : 'The rule that fired is gone from the board. The firing is kept rather than erased — deleting a rule does not un-fire it.',
  });

  const conditionNode = (alert: ApiAlert, index: number): DrillNode => {
    const condition = alert.conditions?.[index] ?? {};
    return {
      id: `alert:${alert.id}:condition:${index}`,
      title: `condition ${index}`,
      subtitle: `${conditionWord(condition.type)} ${condition.threshold ?? '—'}`,
      kind: 'condition',
      measured: condition.threshold != null,
      fields: [
        f('type', 'type', condition.type ?? null),
        f('threshold', 'threshold', condition.threshold ?? null, { mono: true }),
        f('threshold_2', 'second level', condition.threshold_2 ?? null, { mono: true }),
      ],
      children: [payloadTree('as recorded', condition, `alert:${alert.id}:condition:${index}/raw`)],
      leafReason: 'One condition of this rule. It is not a position and cannot be sized.',
    };
  };

  const alertNode = (alert: ApiAlert): DrillNode => {
    const paused = isPaused(alert);
    const own = firedFor(alert.id);
    const conditions = alert.conditions ?? [];
    return {
      id: `alert:${alert.id}`,
      title: alert.name || alert.id,
      subtitle: `${alert.symbol ?? '?'} · ${conditionWord(conditions[0]?.type)} ${conditions[0]?.threshold ?? '—'} · ${paused ? 'paused' : alert.status ?? 'active'}`,
      kind: 'alert',
      measured: true,
      fields: [
        f('id', 'rule', alert.id, { mono: true }),
        f('symbol', 'symbol', alert.symbol ?? null, { mono: true }),
        f('status', 'status', alert.status ?? null, { tone: paused ? 'warn' : 'ok' }),
        f('priority', 'priority', alert.priority ?? null),
        f('channels', 'notifies via', alert.notification_channels?.length ? alert.notification_channels.join(', ') : null, {
          source: alert.notification_channels?.length ? undefined : 'no channel set — the rule can fire without telling anyone',
        }),
        f('triggers', 'times fired', alert.trigger_count ?? own.length, { mono: true }),
        f('last', 'last fired', alert.last_triggered_at ?? own[own.length - 1]?.triggered_at ?? null, { mono: true }),
        f('cooldown', 'cooldown', alert.cooldown_minutes != null ? `${alert.cooldown_minutes} min` : null, { mono: true }),
        f('expires', 'expires', alert.expires_at ?? null, { mono: true }),
      ],
      children: [
        {
          id: `alert:${alert.id}:conditions`,
          title: 'Conditions',
          subtitle: `${conditions.length} condition${conditions.length === 1 ? '' : 's'}`,
          kind: 'conditions',
          measured: conditions.length > 0,
          fields: [f('count', 'conditions', conditions.length, { mono: true })],
          children: conditions.map((_, index) => conditionNode(alert, index)),
          leafReason: conditions.length ? undefined : 'This rule has no condition — it cannot fire. That is a defect, not a quiet rule.',
        },
        {
          id: `alert:${alert.id}:firings`,
          title: 'Firings',
          subtitle: own.length ? `${own.length} recorded` : 'none recorded',
          kind: 'firings',
          measured: own.length > 0,
          fields: [f('count', 'firings', own.length, { mono: true })],
          children: own.map((trigger, index) => triggerNode(trigger, index)),
          leafReason: own.length
            ? undefined
            : 'The engine has recorded no firing of this rule. "No trigger" is a fact about the record, not a claim that the price never crossed.',
        },
        payloadTree('as recorded', alert, `alert:${alert.id}/raw`),
      ],
      leafReason: paused
        ? 'Paused: the rule exists and is not evaluated. Resume or delete it here; neither is a trade.'
        : 'Active. When its condition is met the engine records a firing and announces on the channels above. It never places, closes or sizes an order.',
      actions: [
        paused
          ? { id: 'resume', label: 'Resume', disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined, run: () => actions.resume(alert.id) }
          : { id: 'pause', label: 'Pause', disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined, run: () => actions.pause(alert.id) },
        {
          id: 'delete',
          label: 'Delete alert',
          destructive: true,
          disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined,
          run: () => actions.remove(alert.id),
        },
      ],
    };
  };

  return {
    id: 'alerts',
    title: 'Price alerts',
    subtitle: `${alerts.length} rules · ${triggers.length} recorded firings`,
    kind: 'alerts',
    measured: true,
    fields: [
      f('rules', 'rules', alerts.length, { mono: true }),
      f('active', 'active', alerts.filter((a) => !isPaused(a)).length, { mono: true }),
      f('paused', 'paused', alerts.filter(isPaused).length, { mono: true }),
      f('triggers', 'recorded firings', triggers.length, { mono: true }),
      f('fired_rules', 'rules that fired', new Set(triggers.map((t) => t.alert_id)).size, { mono: true }),
      f('orphans', 'firings with no rule left', orphans.length, {
        mono: true,
        source: orphans.length ? 'the rules were deleted; the firings are kept' : undefined,
      }),
    ],
    children: [...alerts.map(alertNode), ...orphans.map((trigger, index) => triggerNode(trigger, index))],
    leafReason: alerts.length
      ? undefined
      : 'No alert rules on this account yet. Create one above — it notifies; it never places an order.',
    actions: [],
  };
}
