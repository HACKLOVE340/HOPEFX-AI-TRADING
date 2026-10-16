/**
 * Usage — the AI's usage ledger: spend against ceilings, calls actually served,
 * and the response cache.
 *
 * This is the bops UsageLedger surface, and it is here because "what is this AI
 * costing and who is spending it" is a first-class question for an operator, not
 * a footnote on an admin page. The scope line matters: a superadmin sees every
 * operator's spend, an admin sees their own, and the page prints which one the
 * server actually returned (`scope`) rather than which one the reader expected.
 *
 * Prompts in the call log are SHA-256 digests — never text — so this table can
 * be read aloud in a room without leaking a customer's data.
 *
 * Both lists drill down. A served call opens its own record: every attempt with
 * the provider's reason, the tokens, the latency, the storage class, and the full
 * digest — the row shows the summary, the panel shows the evidence. A per-operator
 * row opens the share of the ceiling that operator has used.
 */
import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { BarChart3, Database, DollarSign, PhoneCall } from 'lucide-react';
import { aiCoreApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { DetailPanel, DetailRow, Metric, StatusBadge, fmt, label, panel, useSelection } from '../console';

type Budget = {
  scope?: string; operator?: string; spent_usd?: number; per_operator_ceiling_usd?: number; headroom_usd?: number;
  operators?: Record<string, { spent_usd?: number; calls?: number }>;
  global_spent_usd?: number; global_ceiling_usd?: number; global_headroom_usd?: number;
};
type CallRow = {
  at?: string; correlation_id?: string; operator?: string; role?: string; prompt_sha256?: string;
  attempts?: Array<{ provider?: string; reason?: string }>; served_by?: string; model?: string | null;
  latency_ms?: number; cost_usd?: number; tokens_in?: number; tokens_out?: number; storage?: string; durability?: string;
};
type CallsEnvelope = { scope?: string; calls?: CallRow[]; returned?: number; total_visible?: number; retention?: unknown };
type Cache = { enabled?: boolean; entries?: number; hits?: number; misses?: number; miss_reasons?: Record<string, number>; hit_rate?: number; ttl_s?: number; max_entries?: number };

const UsageWorkspace: React.FC = () => {
  const call = useSelection<CallRow>();
  const spender = useSelection<[string, { spent_usd?: number; calls?: number }]>();
  const budget = useQuery<Budget>({ queryKey: ['ai-core', 'budget'], queryFn: async () => (await aiCoreApi.budget()).data, refetchInterval: 60_000, retry: 1 });
  const calls = useQuery<CallsEnvelope>({ queryKey: ['ai-core', 'calls'], queryFn: async () => (await aiCoreApi.calls(25)).data, refetchInterval: 30_000, retry: 1 });
  const cache = useQuery<Cache>({ queryKey: ['ai-core', 'cache'], queryFn: async () => (await aiCoreApi.cache()).data, refetchInterval: 30_000, retry: 1 });

  const rows = calls.data?.calls ?? [];
  const operators = Object.entries(budget.data?.operators ?? {});
  const unserved = rows.filter((row) => !row.served_by).length;
  const dialled = rows.filter((row) => row.served_by).length;

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Usage ledger</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>What the AI spent, and what it served</h2>
        </div>
        <StatusBadge status={budget.isError ? 'red' : budget.data ? 'green' : 'blue'}>
          SCOPE: {(budget.data?.scope ?? calls.data?.scope ?? 'unmeasured').toUpperCase()}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 780, marginBottom: 0 }}>
        Spend is measured against two ceilings: per operator and platform-wide. Prompts are recorded as SHA-256 digests, so the
        call log below proves what ran and by whom without carrying the content of anyone's question.
      </p>
    </section>

    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
      <Metric name="Spent (this scope)" value={budget.data ? `$${fmt(budget.data.spent_usd ?? 0)}` : 'Unavailable'} sub={budget.data ? `ceiling $${fmt(budget.data.per_operator_ceiling_usd ?? 0)}` : 'budget endpoint unavailable'} status={budget.data ? 'green' : 'muted'} />
      <Metric name="Headroom" value={budget.data ? `$${fmt(budget.data.headroom_usd ?? 0)}` : 'Unavailable'} sub="remaining before refusal" status={(budget.data?.headroom_usd ?? 0) > 0 ? 'green' : 'red'} />
      <Metric name="Platform spend" value={budget.data ? `$${fmt(budget.data.global_spent_usd ?? 0)}` : 'Unavailable'} sub={budget.data ? `of $${fmt(budget.data.global_ceiling_usd ?? 0)} global ceiling` : 'unmeasured'} status={budget.data ? 'blue' : 'muted'} />
      <Metric name="Calls returned" value={calls.data ? `${calls.data.returned ?? rows.length} of ${calls.data.total_visible ?? rows.length}` : 'Unavailable'} sub={calls.data ? `${dialled} served · ${unserved} unserved` : 'call log unavailable'} status={calls.isError ? 'red' : calls.data ? 'green' : 'muted'} />
    </div>

    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.4fr) minmax(280px, .6fr)', gap: 12 }}>
      <section style={{ ...panel, padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><PhoneCall size={14} color="var(--link)" /><div style={label}>Recent model and tool calls</div></div>
        {calls.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The call log did not answer. No call is invented.</p>
          : !calls.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={5} /></div>
          : rows.length ? <div style={{ marginTop: 10, maxHeight: 460, overflowY: 'auto', display: 'grid', gap: 6 }}>
            {rows.map((row, index) => {
              const attempt = row.attempts?.[0];
              const served = Boolean(row.served_by);
              const key = row.correlation_id ?? String(index);
              const open = call.selected === row
                || (row.correlation_id != null && call.selected?.correlation_id === row.correlation_id);
              return <div key={key} style={{ display: 'grid', gap: 0 }}>
                <DetailRow onClick={() => call.select(open ? null : row)} open={open} hint="Open this call's full record">
                  <span style={{ display: 'block', padding: '3px 0' }}>
                    <span style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                      <span style={{ color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 700 }}>{row.model ?? row.served_by ?? 'unresolved'}</span>
                      <span style={{ display: 'flex', gap: 5 }}>
                        <StatusBadge status={served ? 'green' : 'amber'}>{served ? 'SERVED' : 'NOT SERVED'}</StatusBadge>
                        {row.role && <StatusBadge status="muted">{row.role.toUpperCase()}</StatusBadge>}
                      </span>
                    </span>
                    <span style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 5, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
                      <span>{row.at ? row.at.slice(11, 19) : 'time unrecorded'}</span>
                      <span>operator {row.operator ?? 'unrecorded'}</span>
                      <span>latency {fmt(row.latency_ms ?? 0, 0)}ms</span>
                      <span>cost ${fmt(row.cost_usd ?? 0, 4)}</span>
                      {(row.tokens_in || row.tokens_out) ? <span>tokens {row.tokens_in ?? 0}→{row.tokens_out ?? 0}</span> : null}
                      {attempt?.reason && <span>reason {attempt.reason}</span>}
                      {row.storage && <span>{row.storage}</span>}
                    </span>
                    {row.prompt_sha256 && <span style={{ display: 'block', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 4, wordBreak: 'break-all' }}>prompt digest {row.prompt_sha256.slice(0, 32)}…</span>}
                  </span>
                </DetailRow>
                {open && <DetailPanel
                  title={`Call ${row.correlation_id ? row.correlation_id.slice(0, 18) : 'without a correlation id'}`}
                  onClose={() => call.select(null)}
                  facts={[
                    ['Recorded at', row.at ?? 'the ledger recorded no timestamp'],
                    ['Operator', row.operator ?? 'unrecorded'],
                    ['Role', (row.role ?? 'unrecorded').toUpperCase()],
                    ['Served by', row.served_by ?? 'nobody — this call was not served'],
                    ['Model', row.model ?? 'the gateway did not name one'],
                    ['Latency', `${fmt(row.latency_ms ?? 0, 0)}ms`],
                    ['Cost', `$${fmt(row.cost_usd ?? 0, 4)}`],
                    ['Tokens in → out', `${row.tokens_in ?? 0} → ${row.tokens_out ?? 0}`],
                    ['Storage', row.storage ?? 'not reported'],
                    ['Durability', row.durability ?? 'not reported'],
                    ['Prompt digest', row.prompt_sha256 ?? 'not recorded'],
                  ]}>
                  {(row.attempts?.length ?? 0) > 0 ? <div>
                    <strong style={{ color: 'var(--text)' }}>Attempts, in order</strong>
                    <ol style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                      {row.attempts!.map((entry, attemptIndex) => <li key={attemptIndex}>
                        {entry.provider ?? 'unnamed provider'} — {entry.reason ?? 'no reason recorded'}
                      </li>)}
                    </ol>
                  </div> : <p style={{ margin: 0 }}>No attempt was recorded for this entry, so the ledger cannot say which provider was asked.</p>}
                  <p style={{ margin: '8px 0 0' }}>
                    A prompt digest is the SHA-256 of the prompt: it proves the same question was asked twice without storing the
                    question. Unserved calls cost nothing and are recorded rather than dropped.
                  </p>
                </DetailPanel>}
              </div>;
            })}
          </div>
          : <EmptyState icon="·" title="No calls recorded" description="The ledger is empty for this scope. A model call appears here the moment one is served." links={[]} />}
        {calls.data?.retention ? <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}>retention: {typeof calls.data.retention === 'string' ? calls.data.retention : JSON.stringify(calls.data.retention).slice(0, 200)}</p> : null}
      </section>

      <div style={{ display: 'grid', gap: 12 }}>
        <section style={{ ...panel, padding: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><DollarSign size={14} color="var(--ok)" /><div style={label}>Per-operator spend</div></div>
          {budget.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>Budget state unavailable.</p>
            : !budget.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
            : operators.length ? <div style={{ marginTop: 10, display: 'grid', gap: 6 }}>
              {operators.slice(0, 10).map((entry) => {
                const operator = entry[0];
                const spend = entry[1] ?? {};
                const open = spender.selected?.[0] === operator;
                const ceiling = budget.data?.per_operator_ceiling_usd ?? 0;
                const used = spend.spent_usd ?? 0;
                const share = ceiling > 0 ? (used / ceiling) * 100 : null;
                return <div key={operator} style={{ borderBottom: '1px solid var(--border)' }}>
                  <DetailRow onClick={() => spender.select(open ? null : entry)} open={open} hint={`Open ${operator}'s spend`}>
                    <span style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-label)', padding: '6px 0' }}>
                      <span style={{ color: 'var(--text-muted)', wordBreak: 'break-all' }}>{operator.slice(0, 12)}…</span>
                      <strong style={{ color: 'var(--text)' }}>${fmt(used)}{typeof spend.calls === 'number' ? ` · ${spend.calls} calls` : ''}</strong>
                    </span>
                  </DetailRow>
                  {open && <DetailPanel
                    title={`Operator ${operator.slice(0, 12)}…`}
                    onClose={() => spender.select(null)}
                    facts={[
                      ['Spent', `$${fmt(used)}`],
                      ['Calls', typeof spend.calls === 'number' ? String(spend.calls) : 'not recorded'],
                      ['Ceiling', `$${fmt(ceiling)}`],
                      ['Share of ceiling', share === null ? 'no ceiling is configured to compare against' : `${fmt(share, 1)}%`],
                      ['Headroom', `$${fmt(Math.max(ceiling - used, 0))}`],
                    ]}>
                    <p style={{ margin: 0 }}>
                      Spend is the provider-reported cost of calls this operator made inside the current window. A name is shown
                      truncated because the ledger keys it by operator id, and the page prints what the server keyed rather than a
                      display name it does not have.
                    </p>
                  </DetailPanel>}
                </div>;
              })}
            </div>
            : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>No per-operator spend recorded in this scope{budget.data.scope === 'self' ? ' — this role sees only its own row, which is empty' : ''}.</p>}
        </section>

        <section style={{ ...panel, padding: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><Database size={14} color="var(--link)" /><div style={label}>Response cache</div></div>
          {cache.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>Cache state unavailable.</p>
            : !cache.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
            : <div style={{ marginTop: 10, display: 'grid', gap: 6, fontSize: 'var(--fs-label)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}><span style={{ color: 'var(--text-muted)' }}>Enabled</span><strong style={{ color: cache.data.enabled ? 'var(--ok)' : 'var(--text-muted)' }}>{cache.data.enabled ? 'yes' : 'no'}</strong></div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}><span style={{ color: 'var(--text-muted)' }}>Entries</span><strong style={{ color: 'var(--text)' }}>{cache.data.entries ?? 0} of {cache.data.max_entries ?? '—'}</strong></div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}><span style={{ color: 'var(--text-muted)' }}>Hits / misses</span><strong style={{ color: 'var(--text)' }}>{cache.data.hits ?? 0} / {cache.data.misses ?? 0}</strong></div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}><span style={{ color: 'var(--text-muted)' }}>Hit rate</span><strong style={{ color: 'var(--text)' }}>{fmt((cache.data.hit_rate ?? 0) * 100, 1)}%</strong></div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}><span style={{ color: 'var(--text-muted)' }}>TTL</span><strong style={{ color: 'var(--text)' }}>{fmt(cache.data.ttl_s ?? 0, 0)}s</strong></div>
              {Object.entries(cache.data.miss_reasons ?? {}).slice(0, 4).map(([reason, count]) => <div key={reason} style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>miss: {reason}</span><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{count}</span></div>)}
            </div>}
        </section>

        <section style={{ ...panel, padding: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><BarChart3 size={14} color="var(--degraded)" /><div style={label}>What these numbers are not</div></div>
          <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', lineHeight: 1.6, marginBottom: 0 }}>
            Spend is the provider-reported cost of served calls. It is not a trading P&L, not a subscription charge, and not a
            prediction of the month — the ledger records what happened, and an unserved call costs nothing.
          </p>
        </section>
      </div>
    </div>
  </div>;
};

export default UsageWorkspace;
