/**
 * Every incident from one rule — the return trip.
 *
 * `GET /superadmin/alerting/rules/{rule_id}/incidents` (WP-12 backend). The rule
 * section of the master-control dashboard shows a `fire_count` with no way to
 * see the firings behind it, and the incident page shows one firing with no way
 * back to its siblings. This is the other direction, and it is a page rather
 * than a drawer for the same reason the incident is: it is durable, linkable,
 * and returned to.
 *
 * Two distinctions it keeps, both measured on the backend side:
 *
 *   1. **A counter that disagrees with the history is reported, not smoothed
 *      over.** `fire_count_disagrees_with_history` compares the rule's own
 *      counter with the incidents that exist; when they differ, both numbers are
 *      shown and neither is presented as the truth.
 *   2. **Unreadable is not none.** A store that cannot be read is a 503, and the
 *      page says the history is unreadable rather than showing an empty list —
 *      "this rule has never fired" is the sentence that must not be produced by
 *      a failed read (F-50).
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Siren } from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { EmptyState } from '../components/EmptyState';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { Tag } from '../components/system/Data';
import { SeverityBadge } from './superadmin/ui';
import { extractApiError, fmtDateTime, fmtRelative } from '../lib/utils';
import { superadminApi } from '../hooks/useApi';

interface RuleIncident {
  event_id?: string;
  severity?: string;
  detail?: string;
  fired_at?: string;
  id_origin?: string;
}

interface RuleIncidentsPayload {
  rule: { rule_id?: string; name?: string; condition?: string; severity?: string; enabled?: boolean; fire_count?: number | null } | null;
  incidents: RuleIncident[];
  total: number;
  total_matching: number;
  rule_fire_count?: number | null;
  fire_count_disagrees_with_history?: boolean;
}

type PageState = 'loading' | 'loaded' | 'not-found' | 'forbidden' | 'unavailable' | 'error';

const AlertRuleIncidents: React.FC = () => {
  const { ruleId } = useParams<{ ruleId: string }>();
  const [data, setData] = useState<RuleIncidentsPayload | null>(null);
  const [state, setState] = useState<PageState>('loading');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!ruleId) {
      setState('not-found');
      return;
    }
    setState('loading');
    setError(null);
    try {
      const res = await superadminApi.ruleIncidents(ruleId);
      setData(res.data as RuleIncidentsPayload);
      setState('loaded');
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      setData(null);
      setState(status === 503 ? 'unavailable' : status === 404 ? 'not-found' : status === 403 ? 'forbidden' : 'error');
      setError(extractApiError(err, 'The rule’s incidents could not be loaded'));
    }
  }, [ruleId]);

  useEffect(() => {
    void load();
  }, [load]);

  const listHref = '/master-control?section=alerting&tab=fired';

  if (!data) {
    return (
      <PageShell width="standard" title="Rule incidents" breadcrumbs={[{ label: 'Alerting', href: listHref }, { label: 'Rule incidents' }]}>
        <Surface>
          <EmptyState
            icon={Siren}
            title={
              state === 'loading' ? 'Checking this rule'
                : state === 'unavailable' ? 'The incident store is not readable'
                  : state === 'forbidden' ? 'Rule access is not permitted'
                    : state === 'error' ? 'The rule could not be loaded'
                      : 'That rule is not in the register'
            }
            description={
              state === 'loading' ? `Asking the alert store for ${ruleId}…`
                : state === 'unavailable' ? 'The store could not be read, so this page cannot say whether this rule has fired. That is not the same as it never having fired.'
                  : state === 'forbidden' ? 'The alerting API refused access to this account. No incidents are shown.'
                    : state === 'error' ? error ?? 'The alert store failed before it could answer.'
                      : `No alert rule matches ${ruleId}. It may have been deleted — a fired alert outlives its rule, and the incidents still exist under their own rule id.`
            }
            links={[{ label: 'Fired alerts', href: listHref }]}
          />
        </Surface>
      </PageShell>
    );
  }

  const { rule, incidents } = data;
  const fires = data.rule_fire_count;
  const disagree = Boolean(data.fire_count_disagrees_with_history);

  return (
    <PageShell
      width="wide"
      title={rule?.name ?? 'Rule incidents'}
      subtitle={`${incidents.length} incident${incidents.length === 1 ? '' : 's'} in scope · rule ${rule?.rule_id ?? ruleId ?? 'unknown'}`}
      breadcrumbs={[{ label: 'Alerting', href: listHref }, { label: rule?.name ?? 'Rule incidents' }]}
      badge={rule?.enabled === false ? <Tag tone="warn">disabled</Tag> : rule?.severity ? <SeverityBadge severity={rule.severity} /> : null}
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
      {disagree && (
        <Surface tone="raised">
          <SurfaceBody>
            <p className="text-label text-warn" role="status">
              This rule&rsquo;s own counter says <span className="font-mono tabular-nums">{fires === null || fires === undefined ? 'nothing' : String(fires)}</span>
              {' '}while the history holds <span className="font-mono tabular-nums">{incidents.length}</span>. Both numbers are shown;
              neither is presented as the truth until they agree.
            </p>
          </SurfaceBody>
        </Surface>
      )}

      <Surface title={`Incidents from ${rule?.name ?? 'this rule'}`} titleId="ari-list">
        {incidents.length === 0 ? (
          <SurfaceBody>
            <p className="text-label text-dim">
              The store answered, and this rule has no fired incidents in it. That is a measured zero,
              not an unreadable store — the unreadable case cannot render this list at all.
            </p>
          </SurfaceBody>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-label">
              <caption className="sr-only">Incidents fired by this rule</caption>
              <thead>
                <tr className="text-left text-micro uppercase text-faint">
                  <th scope="col" className="px-s4 py-s2 font-medium">Severity</th>
                  <th scope="col" className="px-s4 py-s2 font-medium">Detail as recorded</th>
                  <th scope="col" className="hidden px-s4 py-s2 font-medium sm:table-cell">Fired</th>
                  <th scope="col" className="px-s4 py-s2 text-right font-medium">Incident</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => (
                  <tr key={inc.event_id} className="border-t border-hairline">
                    <td className="px-s4 py-s2"><SeverityBadge severity={inc.severity ?? 'unknown'} /></td>
                    <td className="px-s4 py-s2 text-dim" title={inc.detail ?? ''}>{inc.detail ?? 'not recorded'}</td>
                    <td className="hidden px-s4 py-s2 font-mono tabular-nums text-dim sm:table-cell" title={inc.fired_at ? fmtDateTime(inc.fired_at) : ''}>
                      {inc.fired_at ? fmtRelative(inc.fired_at) : 'not recorded'}
                    </td>
                    <td className="px-s4 py-s2 text-right">
                      {/* A real anchor, not a click handler: this is the row's address,
                          and it must open in a new tab and be copyable (WP-07's rule). */}
                      <Link
                        to={`/alerting/fired/${inc.event_id}`}
                        className="font-mono text-micro text-ink underline underline-offset-2
                                   focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                      >
                        {String(inc.event_id ?? '').slice(0, 8)}…
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Surface>
    </PageShell>
  );
};

export default AlertRuleIncidents;
