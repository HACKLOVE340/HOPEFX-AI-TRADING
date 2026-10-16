/**
 * Tools — what the AI can reach here, and what it deliberately cannot.
 *
 * The server's own boundary report: tools OFFERED to this operator (with their
 * risk tier, whether approval is required, and whether they are callable right
 * now and why not), tools WITHHELD (with the reason each one is withheld), and
 * the DISAGREEMENTS between what is declared and what is registered in the
 * tool bus.
 *
 * The withheld column is the important one. A list of what an agent can do is
 * marketing; a list of what it will not run, and why, is a control. The note
 * this page prints at the bottom is the server's own: a withheld tool is not a
 * missing tool — it is one this surface will not run without an approval
 * nobody here can grant.
 *
 * Both columns drill down now. Opening a tool gives its whole declared record —
 * every field the report carries, not just the three the row had space for — and
 * for a blocked or withheld tool it names what would have to change. A reason an
 * operator can only read as a truncated line is the audit's complaint at a
 * smaller scale.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ShieldOff, Wrench } from 'lucide-react';
import { aiCoreApi } from '../../../hooks/useApi';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { DetailPanel, DetailRow, Metric, StatusBadge, label, panel, useSelection } from '../console';
import type { Tone } from '../console';

type ToolRow = {
  tool?: string; name?: string; risk?: string; summary?: string; requires_approval?: boolean;
  callable_now?: boolean; reason?: string | null; registered_in_bus?: boolean; declared?: boolean; offered_here?: boolean;
};
type ToolsReport = {
  offered?: ToolRow[]; offered_count?: number; withheld?: ToolRow[]; withheld_count?: number;
  disagreements?: Array<{ tool?: string; detail?: string }> | string[];
  boundary?: string; live_mode?: boolean; note?: string; checked_at?: string;
};

const riskTone = (risk: string | undefined): Tone => {
  const r = (risk ?? '').toLowerCase();
  if (r.includes('destruct') || r.includes('write') || r.includes('mutat')) return 'red';
  if (r.includes('read') || r.includes('observe') || r.includes('query')) return 'green';
  return 'amber';
};

/** A tool row and which column it came from — the column is part of the record. */
type SelectedTool = { row: ToolRow; column: 'offered' | 'withheld' };

const yesNo = (value: boolean | undefined, whenUndefined: string): string =>
  value === undefined ? whenUndefined : value ? 'yes' : 'no';

const ToolsWorkspace: React.FC = () => {
  const tool = useSelection<SelectedTool>();
  const report = useQuery<ToolsReport>({ queryKey: ['ai-core', 'tools'], queryFn: async () => (await aiCoreApi.tools()).data, retry: 1, refetchInterval: 60_000 });
  const [riskFilter, setRiskFilter] = useState('All tiers');
  const data = report.data;

  const offered = data?.offered ?? [];
  const withheld = data?.withheld ?? [];
  const disagreements = Array.isArray(data?.disagreements) ? data.disagreements : [];

  const tiers = useMemo(() => {
    const all = [...offered, ...withheld].map((row) => (row.risk ?? 'unspecified').toLowerCase());
    return ['All tiers', ...Array.from(new Set(all)).sort()];
  }, [offered, withheld]);

  const matchesFilter = (row: ToolRow) => riskFilter === 'All tiers' || (row.risk ?? 'unspecified').toLowerCase() === riskFilter;
  const offeredShown = offered.filter(matchesFilter);
  const withheldShown = withheld.filter(matchesFilter);
  const approvalGated = offered.filter((row) => row.requires_approval).length;

  const isOpen = (row: ToolRow, column: 'offered' | 'withheld') => tool.selected?.column === column && tool.selected.row === row;

  /** The whole declared record, as the report carries it. */
  const recordOf = (selected: SelectedTool) => {
    const row = selected.row;
    const facts: Array<[string, string]> = [
      ['Tool', row.tool ?? row.name ?? 'unnamed in the report'],
      ['Risk tier', (row.risk ?? 'unspecified').toUpperCase()],
      ['Reported under', selected.column === 'offered' ? 'offered — this surface will run it' : 'withheld — this surface will not run it'],
      ['Declared', yesNo(row.declared, 'not stated in this report')],
      ['Registered in the tool bus', yesNo(row.registered_in_bus, 'not stated in this report')],
    ];
    if (selected.column === 'offered') {
      facts.push(['Callable now', yesNo(row.callable_now, 'not stated in this report')]);
      facts.push(['Requires approval', yesNo(row.requires_approval, 'not stated in this report')]);
    }
    facts.push(['Reason given', row.reason ?? 'none — the report records no reason for this row']);
    return facts;
  };

  const detail = (selected: SelectedTool) => <DetailPanel
    title={`${selected.row.tool ?? selected.row.name ?? 'Tool'} — ${selected.column}`}
    onClose={() => tool.select(null)}
    facts={recordOf(selected)}>
    {selected.row.summary ? <p style={{ margin: '0 0 8px' }}>{selected.row.summary}</p> : null}
    {selected.column === 'withheld' ? <p style={{ margin: 0 }}>
      A withheld tool is not a missing tool. It exists, the platform knows its risk tier, and this surface will not invoke it —{(
      data?.live_mode ? '' : ' live mode is off; ') }
      invoking a tool of this tier needs a durable human approval bound to the exact invocation, which this page does not collect.
    </p> : selected.row.callable_now ? <p style={{ margin: 0 }}>
      Callable from this surface, at the tier shown. A call is still attributed to the signed-in operator and appears in the
      usage ledger with its cost.
    </p> : <p style={{ margin: 0 }}>
      Offered but not callable right now: {selected.row.reason ?? 'the report records no reason, so treat it as unavailable'}.
      The tool is listed because this surface can reach it in principle — the row says whether it can today.
    </p>}
  </DetailPanel>;

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Tool boundary</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>What the assistant can run — and what it will not</h2>
        </div>
        <StatusBadge status={report.isError ? 'red' : data ? (disagreements.length ? 'amber' : 'green') : 'blue'}>
          {report.isError ? 'BOUNDARY REPORT UNAVAILABLE' : data ? (disagreements.length ? `${disagreements.length} DISAGREEMENTS` : 'DECLARED = REGISTERED') : 'LOADING'}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 780, marginBottom: 0 }}>
        {data?.boundary ?? 'The boundary report states how tool calls are constrained.'}
        {data?.checked_at ? ` Measured ${data.checked_at.slice(0, 19).replace('T', ' ')}.` : ''}
      </p>
    </section>

    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'stretch' }}>
      <Metric name="Offered here" value={data ? String(data.offered_count ?? offered.length) : 'Unavailable'} sub="tools this surface will run" status={data ? 'green' : 'muted'} />
      <Metric name="Withheld here" value={data ? String(data.withheld_count ?? withheld.length) : 'Unavailable'} sub="named with a reason" status={data ? 'amber' : 'muted'} />
      <Metric name="Approval gated" value={data ? String(approvalGated) : 'Unavailable'} sub="offered tools requiring approval" status={approvalGated ? 'amber' : 'green'} />
      <Metric name="Live mode" value={data ? (data.live_mode ? 'ON' : 'off') : 'Unavailable'} sub="live tool mutations permitted" status={data?.live_mode ? 'red' : 'green'} />
    </div>

    <section style={{ ...panel, padding: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
      <span style={label}>Risk tier</span>
      {tiers.map((tier) => <button key={tier} type="button" aria-pressed={riskFilter === tier} onClick={() => setRiskFilter(tier)} style={{ padding: '6px 10px', borderRadius: 6, border: `1px solid ${riskFilter === tier ? 'var(--link)' : 'var(--border)'}`, backgroundColor: riskFilter === tier ? 'var(--accent-soft)' : 'var(--surface)', color: riskFilter === tier ? 'var(--text)' : 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800, textTransform: 'capitalize' }}>{tier}</button>)}
      <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>showing {offeredShown.length} offered · {withheldShown.length} withheld</span>
    </section>

    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 12 }}>
      <section style={{ ...panel, padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><Wrench size={14} color="var(--ok)" /><div style={label}>Offered — callable from this surface</div></div>
        {report.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The boundary report did not answer. No tool is claimed to be available.</p>
          : !data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={4} /></div>
          : offeredShown.length ? <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
            {offeredShown.map((row) => <div key={row.tool ?? row.name} style={{ display: 'grid', gap: 0 }}>
              <DetailRow onClick={() => tool.select(isOpen(row, 'offered') ? null : { row, column: 'offered' })} open={isOpen(row, 'offered')} hint={`Open the declared record for ${row.tool ?? row.name}`}>
                <span style={{ display: 'block', padding: 6 }}>
                  <span style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>{row.tool ?? row.name}</strong>
                    <span style={{ display: 'flex', gap: 5 }}>
                      <StatusBadge status={riskTone(row.risk)}>{(row.risk ?? 'unspecified').toUpperCase()}</StatusBadge>
                      <StatusBadge status={row.callable_now ? 'green' : 'amber'}>{row.callable_now ? 'CALLABLE' : 'BLOCKED'}</StatusBadge>
                      {row.requires_approval && <StatusBadge status="amber">APPROVAL</StatusBadge>}
                    </span>
                  </span>
                  {row.summary && <span style={{ display: 'block', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 5 }}>{row.summary}</span>}
                  {!row.callable_now && row.reason && <span style={{ display: 'block', color: 'var(--degraded)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>not callable: {row.reason}</span>}
                </span>
              </DetailRow>
              {isOpen(row, 'offered') && detail({ row, column: 'offered' })}
            </div>)}
          </div>
          : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>No offered tool matches this tier filter.</p>}
      </section>

      <section style={{ ...panel, padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><ShieldOff size={14} color="var(--degraded)" /><div style={label}>Withheld — named with a reason</div></div>
        {report.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The boundary report did not answer, so no withheld list can be printed either.</p>
          : !data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={4} /></div>
          : withheldShown.length ? <div style={{ marginTop: 10, maxHeight: 460, overflowY: 'auto', display: 'grid', gap: 6 }}>
            {withheldShown.map((row) => <div key={row.tool ?? row.name} style={{ display: 'grid', gap: 0 }}>
              <DetailRow onClick={() => tool.select(isOpen(row, 'withheld') ? null : { row, column: 'withheld' })} open={isOpen(row, 'withheld')} hint={`Why ${row.tool ?? row.name} is withheld`}>
                <span style={{ display: 'block', padding: '6px 4px' }}>
                  <span style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 700 }}>{row.tool ?? row.name}</span>
                    <StatusBadge status={riskTone(row.risk)}>{(row.risk ?? 'unspecified').toUpperCase()}</StatusBadge>
                  </span>
                  <span style={{ display: 'block', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 3 }}>{row.reason ?? 'no reason recorded — treat as unavailable'}</span>
                </span>
              </DetailRow>
              {isOpen(row, 'withheld') && detail({ row, column: 'withheld' })}
            </div>)}
          </div>
          : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>No withheld tool matches this tier filter.</p>}
      </section>
    </div>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}><AlertTriangle size={14} color={disagreements.length ? 'var(--degraded)' : 'var(--ok)'} /><div style={label}>Disagreements — declared against registered</div></div>
      {disagreements.length
        ? <div style={{ marginTop: 10, display: 'grid', gap: 6 }}>
          {disagreements.slice(0, 12).map((entry, index) => {
            const record = typeof entry === 'string' ? { tool: entry } : entry;
            return <div key={record.tool ?? index} style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}><strong>{record.tool ?? 'unnamed'}</strong>{record.detail ? ` — ${record.detail}` : ''}</div>;
          })}
        </div>
        : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', marginBottom: 0 }}>
          None: every tool declared to this surface is registered in the bus, and nothing in the bus is undeclared.
          {typeof data?.note === 'string' ? ` ${data.note}` : ''}
        </p>}
      {report.dataUpdatedAt ? <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 8, marginBottom: 0 }}>Report refreshes every minute; last read {new Date(report.dataUpdatedAt).toLocaleTimeString()}.</p> : null}
    </section>
  </div>;
};

export default ToolsWorkspace;
