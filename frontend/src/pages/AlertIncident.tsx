/**
 * Alert incident — one fired alert, opened.
 *
 * Approved as a design artefact on 2026-10-13: the traversable prototype is
 * `docs/audit/prototypes/WP-12-alert-to-incident/` (28 named checks, PASS; its
 * defect control reproduces a FAIL on demand). This file is that flow becoming
 * production code, absorbed into `frontend/src/pages/` per the approval. The
 * prototype directory is deleted in the same commit, and nothing of it survives
 * here: no prototype route, no review layer, no mock adapter.
 *
 * What it does, and why each part is load-bearing
 * -----------------------------------------------
 *
 * The fired-alert list can only say *that* something fired. Three questions
 * decide what an operator does next, and this page answers them in order:
 *
 *   1. **What fired** — the entry as recorded, with every figure it does not
 *      carry rendered as "not recorded" rather than as a zero or a dash that
 *      reads like a value. `GET /superadmin/alerting/fired/{event_id}`.
 *   2. **What the platform does not know about it** — the backend's own
 *      `unstated` list is given the same visual weight as the recorded facts.
 *      An absent value and an empty value are different facts, and the panel is
 *      the page's reason to exist: without it, "nothing recorded" looks like
 *      "nothing happened".
 *   3. **The rule that produced it** — including the case where the rule has
 *      since been deleted, which is reported as `rule_state: "not_found"` with
 *      the incident still readable, not as an error.
 *
 * The unreadable case is not an empty case. A store that cannot be read answers
 * **503** and this page says so plainly instead of rendering an empty incident;
 * that distinction (F-50) is the reason the backend refuses to answer `0`.
 *
 * Acknowledge is real, and it is not resolution
 * ---------------------------------------------
 * The approved artefact listed acknowledge as a *mock* because the API had no
 * route for it. It now has one — `POST .../acknowledge` records who saw the
 * incident, `DELETE` takes it back, and this page's control is the only caller.
 * The first acknowledgement stands: a second operator sees who saw it first
 * rather than their own name written over it. Nothing here writes
 * `resolved_at`, so the incident keeps saying what the platform cannot tell you.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ExternalLink, Receipt, ShieldAlert, Siren } from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { EmptyState } from '../components/EmptyState';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { KeyValue, MetricStrip, Tag } from '../components/system/Data';
import { ActionBanner } from '../components/ActionBanner';
import { ConfirmDialog, SeverityBadge } from './superadmin/ui';
import { extractApiError, fmtDateTime, fmtRelative } from '../lib/utils';
import { superadminApi } from '../hooks/useApi';

/** Absent is absent: the one rule every figure on this page obeys. */
const NOT_RECORDED = 'not recorded';

/**
 * The incident entry as the writer stores it.
 *
 * Every field is optional because the alert writer records a *subset* and the
 * page must be able to say which subset. `acknowledged_by`/`acknowledged_at`
 * are present only once someone has acknowledged, which is exactly why their
 * absence is information rather than an error.
 */
interface IncidentEntry {
  event_id?: string;
  rule_id?: string;
  rule_name?: string;
  severity?: string;
  detail?: string;
  fired_at?: string;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  trace_id?: string | null;
  correlation_id?: string | null;
  measured_value?: number | string | null;
  threshold?: number | string | null;
  resolved_at?: string | null;
}

interface AlertRuleRecord {
  rule_id?: string;
  name?: string;
  condition?: string;
  severity?: string;
  channels?: string[];
  enabled?: boolean;
  fire_count?: number | null;
  last_fired?: string | null;
}

interface IncidentPayload {
  incident_id: string;
  id_origin?: 'stored' | 'derived_from_content' | string;
  incident: IncidentEntry;
  rule: AlertRuleRecord | null;
  rule_state?: 'found' | 'not_found' | 'not_recorded' | string;
  rule_id?: string | null;
  rule_fire_count?: number | null;
  rule_last_fired?: string | null;
  trace?: { trace_id?: string | null; correlation_id?: string | null; reason?: string | null };
  unstated?: string[];
  scope?: { severity?: string | null; rule_id?: string | null; limit?: number };
  acknowledgement?: {
    acknowledged_by?: string | null;
    acknowledged_at?: string | null;
    changed?: boolean;
    already_acknowledged?: boolean;
  };
}

/** The human name of a field the backend listed as unstated. */
const FIELD_LABEL: Record<string, string> = {
  trace_id: 'trace id',
  correlation_id: 'correlation id',
  measured_value: 'the measured value',
  threshold: 'the threshold it was compared against',
  acknowledged_by: 'whether anyone has acknowledged it',
  resolved_at: 'when it was resolved',
};

const errStatus = (e: unknown): number | undefined =>
  (e as { response?: { status?: number } })?.response?.status;

const errDetailReason = (e: unknown): string | null => {
  const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (detail && typeof detail === 'object' && 'reason' in (detail as object)) {
    return String((detail as { reason?: unknown }).reason ?? '') || null;
  }
  return null;
};

/** A figure the record does not carry is not a zero. */
const value = (v: number | string | null | undefined): string => {
  if (v === null || v === undefined) return NOT_RECORDED;
  const s = String(v).trim();
  return s === '' ? NOT_RECORDED : s;
};

type PageState = 'loading' | 'loaded' | 'not-found' | 'forbidden' | 'unavailable' | 'error';

const AlertIncident: React.FC = () => {
  const { eventId } = useParams<{ eventId: string }>();
  const [searchParams] = useSearchParams();
  const [data, setData] = useState<IncidentPayload | null>(null);
  const [state, setState] = useState<PageState>('loading');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [silenceOpen, setSilenceOpen] = useState(false);
  const [silenceMinutes, setSilenceMinutes] = useState(60);

  /* The scope the operator arrived with is carried in the URL, so Back and a
     copied link both restore the list they were looking at. */
  const scope = {
    severity: searchParams.get('severity') ?? '',
    rule_id: searchParams.get('rule_id') ?? '',
  };
  const listHref = `/master-control?section=alerting&tab=fired${scope.severity ? `&severity=${encodeURIComponent(scope.severity)}` : ''}${scope.rule_id ? `&rule_id=${encodeURIComponent(scope.rule_id)}` : ''}`;
  const scopeParams: Record<string, string> = {};
  if (scope.severity) scopeParams.severity = scope.severity;
  if (scope.rule_id) scopeParams.rule_id = scope.rule_id;

  const load = useCallback(async () => {
    if (!eventId) {
      setState('not-found');
      return;
    }
    setState('loading');
    setError(null);
    try {
      const res = await superadminApi.alertIncident(eventId, scopeParams);
      const payload = res.data as IncidentPayload | null;
      // A 200 without an incident is not an incident. Rendering the page on an
      // empty body would show a frame of "not recorded" that implies a record.
      if (!payload || !payload.incident) {
        setData(null);
        setState('not-found');
        return;
      }
      setData(payload);
      setState('loaded');
    } catch (err) {
      const status = errStatus(err);
      setData(null);
      if (status === 503) {
        setState('unavailable');
      } else if (status === 404) {
        setState('not-found');
      } else if (status === 403) {
        setState('forbidden');
      } else {
        setState('error');
      }
      setError(extractApiError(err, 'The incident could not be loaded'));
    }
    // `scopeParams` is derived from the URL on every render; the id and the two
    // scope values are the whole dependency set.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId, scope.severity, scope.rule_id]);

  useEffect(() => {
    void load();
  }, [load]);

  const acknowledge = async () => {
    if (!eventId) return;
    setBusy(true);
    setMsg('');
    try {
      const res = await superadminApi.acknowledgeIncident(eventId, scopeParams);
      const payload = res.data as IncidentPayload;
      setData(payload);
      setMsgOk(true);
      setMsg(
        payload.acknowledgement?.already_acknowledged
          ? `Already acknowledged by ${payload.acknowledgement.acknowledged_by ?? 'another operator'} — that record stands`
          : `Acknowledged by ${payload.acknowledgement?.acknowledged_by ?? 'you'}`,
      );
    } catch (err) {
      setMsgOk(false);
      const reason = errDetailReason(err);
      setMsg(
        `${extractApiError(err, 'The acknowledgement was not written')}`
        + (reason ? ` (${reason})` : '')
        + ' — the incident is still unacknowledged',
      );
    } finally {
      setBusy(false);
    }
  };

  const undoAcknowledge = async () => {
    if (!eventId) return;
    setBusy(true);
    setMsg('');
    try {
      const res = await superadminApi.unacknowledgeIncident(eventId, scopeParams);
      setData(res.data as IncidentPayload);
      setMsgOk(true);
      setMsg('Acknowledgement withdrawn — the record is unacknowledged again');
    } catch (err) {
      setMsgOk(false);
      setMsg(extractApiError(err, 'The acknowledgement could not be withdrawn'));
    } finally {
      setBusy(false);
    }
  };

  const silenceRule = async () => {
    const ruleId = data?.rule?.rule_id;
    if (!ruleId) return;
    setBusy(true);
    setMsg('');
    try {
      await superadminApi.silenceAlert(ruleId, silenceMinutes);
      setMsgOk(true);
      setMsg(`Rule silenced for ${silenceMinutes} minutes — it keeps evaluating, it stops notifying`);
    } catch (err) {
      setMsgOk(false);
      setMsg(extractApiError(err, 'Silence failed'));
    } finally {
      setBusy(false);
      setSilenceOpen(false);
    }
  };

  /* ── the states where there is no incident to show ───────────────────────── */

  if (!data) {
    const title = state === 'loading'
      ? 'Checking this incident'
      : state === 'unavailable'
        ? 'The incident store is not readable'
        : state === 'forbidden'
          ? 'Incident access is not permitted'
          : state === 'error'
            ? 'The incident could not be loaded'
            : 'That incident is not in the history';
    const description = state === 'loading'
      ? (eventId ? `Asking the alert store for ${eventId}…` : 'Checking the incident link…')
      : state === 'unavailable'
        ? 'The alert store could not be read, so this page cannot say whether the incident exists. '
          + 'That is not the same as it being absent, and it is deliberately not shown as an empty record.'
        : state === 'forbidden'
          ? 'The alerting API refused access to this account. No incident state is shown.'
          : state === 'error'
            ? error ?? 'The alert store failed before it could confirm the incident.'
            : eventId
              ? `No fired alert in the history matches ${eventId}. It may have aged out of the 30-day window, or the link may be wrong.`
              : 'No incident was named in the link.';

    return (
      <PageShell
        width="standard"
        title="Fired alert"
        breadcrumbs={[{ label: 'Alerting', href: listHref }, { label: 'Incident' }]}
      >
        <Surface>
          <EmptyState
            icon={state === 'unavailable' ? ShieldAlert : Receipt}
            title={title}
            description={description}
            links={[
              { label: 'Fired alerts', href: listHref },
              { label: 'Master control', href: '/master-control?section=alerting&tab=fired' },
            ]}
          />
          {(state === 'error' || state === 'unavailable') && (
            <div className="border-t border-hairline px-card py-s3 text-label text-dim" role="alert">
              {error ?? 'The store request failed.'}{' '}
              <button type="button" className="underline cursor-pointer" onClick={() => void load()}>
                Try again
              </button>
            </div>
          )}
        </Surface>
      </PageShell>
    );
  }

  /* ── the incident ────────────────────────────────────────────────────────── */

  const { incident, rule, unstated = [] } = data;
  const severity = (incident.severity ?? '').toLowerCase();
  const ruleName = incident.rule_name ?? rule?.name ?? null;
  const acknowledgedBy = incident.acknowledged_by ?? null;
  const ruleGone = data.rule_state === 'not_found';
  const disagree = Boolean(
    data.rule && data.rule_fire_count !== null && data.rule_fire_count !== undefined
    && incident.rule_id
    && data.rule_state === 'found'
    && Number(data.rule_fire_count) === 0,
  );

  const crumbs = [
    { label: 'Alerting', href: listHref },
    { label: ruleName ? `${ruleName}` : 'Fired alert' },
  ];

  return (
    <PageShell
      width="wide"
      title={ruleName ?? 'Fired alert'}
      subtitle={`${severity ? severity.toUpperCase() : 'Severity not recorded'} · fired ${fmtRelative(incident.fired_at)} · incident ${data.incident_id.slice(0, 8)}`}
      breadcrumbs={crumbs}
      badge={<SeverityBadge severity={incident.severity ?? 'unknown'} />}
      actions={
        <Link
          to={listHref}
          className="inline-flex min-h-touch items-center gap-s2 rounded-sm2 border border-edge px-s4
                     text-label font-semibold text-ink no-underline transition-colors duration-fast
                     ease-out hover:border-accent focus-visible:outline-none focus-visible:ring-2
                     focus-visible:ring-focus"
        >
          <ArrowLeft size={13} strokeWidth={2} aria-hidden />
          Fired alerts
        </Link>
      }
    >
      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      {/* The record, and the one control that acts on it. */}
      <Surface title="What fired" titleId="ai-fired">
        <div className="flex flex-wrap items-center justify-between gap-s3 border-b border-hairline px-card py-s3">
          {acknowledgedBy ? (
            <>
              <span className="flex items-center gap-s2 text-label text-dim">
                <Tag tone="gain">acknowledged</Tag>
                <span>
                  by <span className="text-ink">{acknowledgedBy}</span>
                  {incident.acknowledged_at ? ` · ${fmtRelative(incident.acknowledged_at)}` : ''}
                </span>
              </span>
              <button
                type="button"
                onClick={() => void undoAcknowledge()}
                disabled={busy}
                className="min-h-touch rounded-sm2 border border-edge px-s3 text-label text-dim
                           transition-colors duration-fast hover:border-accent hover:text-ink
                           focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus
                           disabled:opacity-40"
              >
                Withdraw
              </button>
            </>
          ) : (
            <>
              <span className="text-label text-dim">
                No one has acknowledged this incident yet.
              </span>
              <button
                type="button"
                onClick={() => void acknowledge()}
                disabled={busy}
                className="min-h-touch rounded-sm2 border border-edge px-s4 text-label font-semibold
                           text-ink transition-colors duration-fast hover:border-accent
                           focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus
                           disabled:opacity-40"
              >
                Acknowledge
              </button>
            </>
          )}
        </div>
        <KeyValue
          rows={[
            { label: 'Rule', value: ruleName ?? NOT_RECORDED },
            { label: 'Rule id', value: value(incident.rule_id) },
            { label: 'Detail as recorded', value: value(incident.detail) },
            { label: 'Fired at', value: incident.fired_at ? fmtDateTime(incident.fired_at) : NOT_RECORDED },
            { label: 'Measured value', value: value(incident.measured_value) },
            { label: 'Threshold', value: value(incident.threshold) },
            { label: 'Acknowledged by', value: acknowledgedBy ?? NOT_RECORDED },
            { label: 'Resolved at', value: value(incident.resolved_at) },
          ]}
        />
      </Surface>

      <MetricStrip
        items={[
          { label: 'Severity', value: severity ? severity.toUpperCase() : NOT_RECORDED },
          {
            label: 'Fired',
            value: incident.fired_at ? fmtRelative(incident.fired_at) : NOT_RECORDED,
            sub: incident.fired_at ? fmtDateTime(incident.fired_at) : undefined,
          },
          {
            label: 'Rule fires on record',
            value: data.rule_fire_count === null || data.rule_fire_count === undefined
              ? NOT_RECORDED
              : String(data.rule_fire_count),
            sub: data.rule ? 'its own counter' : 'no rule to ask',
          },
          {
            label: 'Incident id',
            value: `${data.incident_id.slice(0, 8)}…`,
            sub: data.id_origin === 'derived_from_content' ? 'derived from content, not stored' : 'stored with the entry',
          },
        ]}
      />

      {/* The signature panel: absence given the same weight as presence. */}
      <Surface title="What this record does not tell you" titleId="ai-unstated" tone={unstated.length ? 'accent' : 'default'}>
        <SurfaceBody>
          {unstated.length === 0 ? (
            <p className="text-label text-dim">
              Every field this platform knows how to record about a firing is present on this incident.
            </p>
          ) : (
            <>
              <p className="text-label text-dim">
                The platform does not record the following about this firing. They are named because
                &ldquo;absent&rdquo; and &ldquo;empty&rdquo; must not look the same:
              </p>
              <ul className="mt-s2 flex list-disc flex-col gap-s1 pl-s5 text-label text-dim">
                {unstated.map((field) => (
                  <li key={field}>
                    <span className="font-mono text-micro text-faint">{field}</span>
                    {' — '}
                    {FIELD_LABEL[field] ?? 'not recorded for this firing'}
                  </li>
                ))}
              </ul>
            </>
          )}
          {data.trace?.reason && (
            <p className="mt-s3 text-label text-dim">
              Trace: not recorded — {data.trace.reason}.
            </p>
          )}
        </SurfaceBody>
      </Surface>

      {/* The rule that produced it — including the case where it is gone. */}
      <Surface title="The rule that produced it" titleId="ai-rule">
        {data.rule && (
          <div className="flex flex-wrap items-center gap-s2 border-b border-hairline px-card py-s3">
            <Link
              to={`/alerting/rules/${data.rule.rule_id}/incidents`}
              className="inline-flex min-h-touch items-center gap-s1 rounded-sm2 border border-edge
                         px-s3 text-label text-ink no-underline transition-colors duration-fast
                         hover:border-accent focus-visible:outline-none focus-visible:ring-2
                         focus-visible:ring-focus"
            >
              <ExternalLink size={12} strokeWidth={2} aria-hidden />
              Every incident from this rule
            </Link>
            <button
              type="button"
              onClick={() => setSilenceOpen(true)}
              disabled={busy}
              className="min-h-touch rounded-sm2 border border-edge px-s3 text-label text-dim
                         transition-colors duration-fast hover:border-accent hover:text-ink
                         focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus
                         disabled:opacity-40"
            >
              Silence this rule…
            </button>
          </div>
        )}
        {rule ? (
          <KeyValue
            rows={[
              { label: 'Name', value: rule.name ?? NOT_RECORDED },
              { label: 'Condition', value: rule.condition ?? NOT_RECORDED },
              { label: 'Enabled', value: rule.enabled === undefined ? NOT_RECORDED : rule.enabled ? 'yes' : 'no' },
              { label: 'Channels', value: rule.channels?.length ? rule.channels.join(', ') : NOT_RECORDED },
              { label: 'Fire count on the rule', value: rule.fire_count === null || rule.fire_count === undefined ? NOT_RECORDED : String(rule.fire_count) },
              { label: 'Last fired', value: rule.last_fired ? fmtDateTime(rule.last_fired) : NOT_RECORDED },
            ]}
          />
        ) : (
          <SurfaceBody>
            <p className="flex items-start gap-s2 text-label text-dim">
              <Siren size={14} strokeWidth={2} aria-hidden className="mt-[2px] shrink-0" />
              <span>
                <span className="text-ink">
                  {ruleGone
                    ? 'The rule that fired this alert has been deleted.'
                    : 'This incident does not name the rule that produced it.'}
                </span>{' '}
                {ruleGone
                  ? `The firing outlived the rule${incident.rule_id ? ` (${incident.rule_id})` : ''}, so its condition and channels are no longer available — the incident stays readable rather than becoming an error.`
                  : 'The alert writer recorded no rule id for this firing, so there is nothing to look up.'}
              </span>
            </p>
          </SurfaceBody>
        )}
        {disagree && (
          <SurfaceBody className="border-t border-hairline">
            <p className="text-label text-warn" role="status">
              The rule&rsquo;s own counter says it has never fired, and this incident exists. Reconcile the
              counter before trusting it.
            </p>
          </SurfaceBody>
        )}
      </Surface>

      {silenceOpen && rule && (
        <ConfirmDialog
          title="Silence this rule"
          message="The rule keeps evaluating; it stops notifying until the window ends. This affects the rule, not only this incident."
          confirmLabel={`Silence for ${silenceMinutes} min`}
          variant="warning"
          onConfirm={() => void silenceRule()}
          onCancel={() => setSilenceOpen(false)}
        >
          <label className="block text-label text-dim">
            How long
            <select
              value={String(silenceMinutes)}
              onChange={(e) => setSilenceMinutes(parseInt(e.target.value, 10))}
              className="mt-s2 min-h-touch w-full rounded-sm2 border border-edge bg-surface px-s3
                         text-label text-ink focus-visible:outline-none focus-visible:ring-2
                         focus-visible:ring-focus"
            >
              {[15, 30, 60, 240, 720, 1440].map((m) => (
                <option key={m} value={m}>
                  {m < 60 ? `${m} minutes` : m === 60 ? '1 hour' : `${m / 60} hours`}
                </option>
              ))}
            </select>
          </label>
        </ConfirmDialog>
      )}
    </PageShell>
  );
};

export default AlertIncident;
