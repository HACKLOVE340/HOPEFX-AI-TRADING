/**
 * Alert detail — one alert, its conditions, and what it has actually done.
 *
 * `/alerts` lists what the user has set. The list can say an alert is active and
 * how many times it has fired; it cannot say what the condition is, how it was
 * allowed to notify, or when it last went off. Those are the questions someone
 * asks about an alert that keeps firing, and answering them needed a page.
 *
 * The record comes from `GET /api/alerts/{alert_id}` and the history from
 * `GET /api/alerts/history/triggers?alert_id=`, both of which already existed and
 * both of which are ownership-checked at the source — a 404 for another
 * account's alert, deliberately not a 403, so the response does not confirm that
 * an id is real. Nothing here writes: pause, edit and delete remain on the list
 * page, where the user is looking at the whole set and can see what changed.
 *
 * Note which alert family this is. `/api/signals/alerts` is a *different* store
 * — a process-global dict with no owner column — and it is not used here; that
 * one is reported separately and is not a source this page should legitimise.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Bell } from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { EmptyState } from '../components/EmptyState';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { KeyValue, MetricStrip, Tag } from '../components/system/Data';
import { extractApiError, fmtDateTime, fmtRelative } from '../lib/utils';
import { api } from '../hooks/useApi';

const DASH = '—';

interface AlertCondition {
  type: string;
  threshold: number;
  threshold_2?: number;
}

interface AlertRecord {
  id: string;
  name?: string;
  symbol?: string;
  conditions?: AlertCondition[];
  status?: string;
  priority?: string;
  notification_channels?: string[];
  created_at?: string;
  trigger_count?: number;
  /** Present on records that carry them; absent is absent. */
  last_triggered?: string | null;
  expires_at?: string | null;
  cooldown_minutes?: number | null;
  max_triggers?: number | null;
}

interface TriggerRecord {
  alert_id?: string;
  triggered_at?: string;
  price?: number | null;
  message?: string;
}

/** A condition, in words, including the second threshold when there is one. */
const conditionText = (c: AlertCondition): string => {
  const second = typeof c.threshold_2 === 'number' ? ` / ${c.threshold_2}` : '';
  return `${String(c.type).replace(/_/g, ' ')} ${c.threshold}${second}`;
};

const AlertDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [alert, setAlert] = useState<AlertRecord | null>(null);
  const [triggers, setTriggers] = useState<TriggerRecord[] | null>(null);
  const [state, setState] = useState<'loading' | 'loaded' | 'closed-not-found' | 'forbidden' | 'error'>('loading');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!id) {
      setState('closed-not-found');
      return;
    }
    setState('loading');
    setError(null);
    try {
      const res = await api.get(`/alerts/${id}`);
      const record = res.data as AlertRecord | null;
      if (!record || !record.id) {
        setAlert(null);
        setState('closed-not-found');
        return;
      }
      setAlert(record);
      setState('loaded');
      // History is a second, optional read. If it fails, the alert itself is
      // still shown and the history says so — one failed pane must not blank
      // the page that was successfully loaded.
      try {
        const history = await api.get('/alerts/history/triggers', { params: { alert_id: id, limit: 25 } });
        const rows = history.data;
        setTriggers(Array.isArray(rows) ? (rows as TriggerRecord[]) : []);
      } catch {
        setTriggers(null);
      }
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      setState(status === 404 ? 'closed-not-found' : status === 403 ? 'forbidden' : 'error');
      setError(extractApiError(err, 'Alert could not be loaded'));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // The alert as a place: the two reads this page already made, opened as
  // exchange → alert → condition → field, with the trigger history hanging under
  // the same record. No request of its own.
  const board = useLiveBoard({
    id: 'alert-detail',
    title: 'Alert record',
    subtitle: 'the alert and its trigger history, from the reads this page made',
    sources: [
      {
        id: 'alert',
        label: 'Alert',
        endpoint: `/api/alerts/${encodeURIComponent(id ?? '')}`,
        note: 'the record this page resolved',
      },
      {
        id: 'triggers',
        label: 'Trigger history',
        endpoint: '/api/alerts/history/triggers',
        note: 'narrowed to this alert; an empty list here is an alert that has not fired',
      },
    ],
  });

  const crumbs = [
    { label: 'Price alerts', href: '/alerts' },
    { label: alert?.name || alert?.symbol || 'Alert' },
  ];

  if (!alert) {
    const title = state === 'loading'
      ? 'Checking this alert'
      : state === 'forbidden'
        ? 'Alert access is not permitted'
        : state === 'error'
          ? 'Alert could not be loaded'
          : 'That alert is not on this account';
    const description = state === 'loading'
      ? (id ? `Asking the alert engine for ${id}…` : 'Checking the alert link…')
      : state === 'forbidden'
        ? 'The alerts API refused access to this account. No alert state is shown.'
        : state === 'error'
          ? error ?? 'The alert request failed before it could confirm the alert.'
          : id
            ? `No alert on this account matches ${id}. It may have been deleted, or it may belong to another account.`
            : 'No alert was named in the link.';
    return (
      <PageShell title="Alert" width="standard" breadcrumbs={crumbs}>
        <Surface>
          <EmptyState
            icon={Bell}
            title={title}
            description={description}
            links={[
              { label: 'Price alerts', href: '/alerts' },
              { label: 'Signals', href: '/signals' },
            ]}
          />
          {(state === 'error' || state === 'forbidden') && (
            <div className="border-t border-hairline px-card py-s3 text-label text-dim" role="alert">
              {state === 'forbidden' ? 'Access was denied by the alerts API.' : 'The source request failed.'}{' '}
              <button type="button" className="underline cursor-pointer" onClick={() => void load()}>
                Try again
              </button>
            </div>
          )}
        </Surface>
      </PageShell>
    );
  }

  const status = (alert.status ?? '').toLowerCase();
  const conditions = alert.conditions ?? [];
  const first = conditions[0];
  const channels = alert.notification_channels ?? [];
  const count = typeof alert.trigger_count === 'number' ? alert.trigger_count : null;
  const last = alert.last_triggered ?? triggers?.[0]?.triggered_at ?? null;

  return (
    <PageShell
      width="wide"
      title={alert.name || alert.symbol || 'Alert'}
      subtitle={`${alert.symbol ?? DASH} · ${first ? conditionText(first) : 'no condition recorded'}`}
      breadcrumbs={crumbs}
      badge={<Tag tone={status === 'active' ? 'gain' : status === 'paused' || status === 'expired' ? 'warn' : 'neutral'}>{status || 'unknown'}</Tag>}
      actions={
        <Link
          to="/alerts"
          className="inline-flex min-h-touch items-center gap-s2 rounded-sm2 border border-edge px-s4
                     text-label font-semibold text-ink no-underline transition-colors duration-fast
                     ease-out hover:border-accent focus-visible:outline-none focus-visible:ring-2
                     focus-visible:ring-focus"
        >
          <ArrowLeft size={13} strokeWidth={2} aria-hidden />
          All alerts
        </Link>
      }
    >
      <Surface tone="raised">
        <div className="flex flex-wrap items-start justify-between gap-s4 p-card">
          <div className="flex flex-col gap-s1">
            <span className="font-mono text-micro uppercase tabular-nums text-faint">{alert.id}</span>
            <span className="text-label text-dim">Times this alert has fired</span>
          </div>
          <div className="text-right">
            <div className="font-mono text-hero font-bold tabular-nums text-strong">
              {count === null ? DASH : count}
            </div>
            <div className="mt-s1 font-mono text-micro tabular-nums text-faint">
              {last ? `last fired ${fmtRelative(last)}` : 'it has not fired yet'}
            </div>
          </div>
        </div>
      </Surface>

      <MetricStrip
        items={[
          { label: 'Status', value: status ? status.toUpperCase() : DASH },
          { label: 'Priority', value: (alert.priority ?? DASH).toString().toUpperCase() },
          { label: 'Conditions', value: conditions.length || DASH },
          { label: 'Channels', value: channels.length ? channels.join(', ') : DASH },
          { label: 'Created', value: fmtDateTime(alert.created_at) },
        ]}
      />

      <PayloadWorkspace config={board} testId="alert-detail-workspace" height={230} />

      <div className="grid gap-grid [grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr))]">
        <Surface title="Conditions" titleId="ad-conditions">
          {conditions.length === 0 ? (
            <SurfaceBody className="text-label text-dim">
              This alert carries no condition. It would be better to say so plainly than to show an
              empty list that looks like a loading state.
            </SurfaceBody>
          ) : (
            <KeyValue
              rows={conditions.map((c, i) => ({
                label: `Condition ${i + 1}`,
                value: conditionText(c),
              }))}
            />
          )}
          <SurfaceBody className="border-t border-hairline">
            <KeyValue
              rows={[
                { label: 'Cooldown', value: alert.cooldown_minutes == null ? DASH : `${alert.cooldown_minutes} min` },
                { label: 'Max triggers', value: alert.max_triggers == null ? DASH : String(alert.max_triggers) },
                { label: 'Expires', value: alert.expires_at ? fmtDateTime(alert.expires_at) : DASH },
              ]}
            />
          </SurfaceBody>
        </Surface>

        <Surface title="Trigger history" titleId="ad-history">
          {triggers === null ? (
            <SurfaceBody className="text-label text-dim">
              The trigger history could not be read. The alert itself is shown above; this pane is
              empty because the request failed, not because nothing happened.
            </SurfaceBody>
          ) : triggers.length === 0 ? (
            <SurfaceBody className="text-label text-dim">
              This alert has not fired. Nothing has been recorded for it yet.
            </SurfaceBody>
          ) : (
            <SurfaceBody className="flex flex-col gap-s2">
              {triggers.map((t, i) => (
                <div
                  key={`${t.triggered_at ?? 'trigger'}-${i}`}
                  className="flex items-baseline justify-between gap-s4 border-b border-hairline pb-s2 last:border-b-0"
                >
                  <span className="text-label text-ink">{t.message || 'Condition met'}</span>
                  <span className="font-mono text-micro tabular-nums text-dim">
                    {t.triggered_at ? fmtDateTime(t.triggered_at) : DASH}
                    {typeof t.price === 'number' ? ` @ ${t.price}` : ''}
                  </span>
                </div>
              ))}
            </SurfaceBody>
          )}
        </Surface>
      </div>
    </PageShell>
  );
};

export default AlertDetail;
