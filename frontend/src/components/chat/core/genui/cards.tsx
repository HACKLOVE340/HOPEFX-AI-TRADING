/**
 * Card bodies for the registered ui/1.0 components. Each reads only its own
 * validated props; every figure comes from there, and a missing one reads
 * "Unavailable" with its reason. Colours and sizes are tokens only.
 */
import React, { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp } from 'lucide-react';
import type { Metric } from './descriptor';
import { formatValue, metricText, shortTime, toneColor } from './format';

const grid: React.CSSProperties = {
  display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(9.5em, 1fr))', gap: 'var(--sp-2)', margin: 0,
};

export function MetricGrid({ metrics }: { metrics: Metric[] }) {
  return (
    <dl style={grid}>
      {metrics.map(m => {
        const missing = (m.value === null || m.value === undefined) && !m.text;
        return (
          <div key={m.key} style={{ minWidth: 0 }}>
            <dt style={{ color: 'var(--chat-meta)', fontSize: 'var(--fs-micro)' }}>{m.label}</dt>
            <dd
              style={{ margin: 0, fontVariantNumeric: 'tabular-nums', color: missing ? 'var(--text-faint)' : toneColor(m.tone) }}
              title={missing ? m.unavailable_reason ?? 'Unavailable' : undefined}
            >
              {metricText(m)}
              {missing && m.unavailable_reason && (
                <span style={{ display: 'block', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
                  because {m.unavailable_reason}
                </span>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

export function MetricCardBody({ props }: { props: Record<string, unknown> }) {
  const metrics = (props.metrics as Metric[]) ?? [];
  return (
    <>
      <MetricGrid metrics={metrics} />
      {typeof props.note === 'string' && props.note && (
        <p style={{ margin: 'var(--sp-2) 0 0', color: 'var(--chat-meta)' }}>{props.note}</p>
      )}
    </>
  );
}

const STATE_LABEL: Record<string, string> = {
  operational: 'Operational', degraded: 'Degraded', down: 'Down', unknown: 'Unknown', maintenance: 'Maintenance',
};
const STATE_COLOUR: Record<string, string> = {
  operational: 'var(--gain)', degraded: 'var(--warn)', down: 'var(--loss)', unknown: 'var(--text-faint)', maintenance: 'var(--warn)',
};

interface StatusItem { name: string; state: string; detail?: string | null; latency_ms?: number | null }

export function StatusPanelBody({ props }: { props: Record<string, unknown> }) {
  const overall = String(props.overall ?? 'unknown');
  const components = (props.components as StatusItem[]) ?? [];
  return (
    <>
      <p style={{ margin: '0 0 var(--sp-2)' }}>
        {/* State is never colour alone: the word is always printed. */}
        <strong style={{ color: STATE_COLOUR[overall] }}>{STATE_LABEL[overall] ?? overall}</strong>
        {' — '}{String(props.headline ?? '')}
      </p>
      {components.length > 0 && (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 'var(--sp-1)' }}>
          {components.map(c => (
            <li key={c.name} style={{ display: 'grid', gridTemplateColumns: 'minmax(7em, auto) auto 1fr', gap: 'var(--sp-2)', alignItems: 'baseline' }}>
              <span style={{ textTransform: 'capitalize' }}>{c.name}</span>
              <span style={{ color: STATE_COLOUR[c.state] }}>{STATE_LABEL[c.state] ?? c.state}</span>
              <span style={{ color: 'var(--chat-meta)', minWidth: 0, overflowWrap: 'anywhere' }}>
                {c.detail}{typeof c.latency_ms === 'number' ? ` · ${c.latency_ms.toFixed(0)} ms` : ''}
              </span>
            </li>
          ))}
        </ul>
      )}
      {Array.isArray(props.metrics) && (props.metrics as Metric[]).length > 0 && (
        <div style={{ marginTop: 'var(--sp-2)' }}><MetricGrid metrics={props.metrics as Metric[]} /></div>
      )}
    </>
  );
}

interface Column { key: string; label: string; format: string; sortable: boolean }

export function DataTableBody({ props, title }: { props: Record<string, unknown>; title: string }) {
  const columns = useMemo(() => (props.columns as Column[]) ?? [], [props.columns]);
  const rows = useMemo(() => (props.rows as Record<string, unknown>[]) ?? [], [props.rows]);
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [filter, setFilter] = useState('');
  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const kept = f ? rows.filter(r => columns.some(c => String(r[c.key] ?? '').toLowerCase().includes(f))) : rows;
    if (!sort) return kept;
    return [...kept].sort((a, b) => {
      const x = a[sort.key];
      const y = b[sort.key];
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x < y ? -1 : 1) * sort.dir;
    });
  }, [rows, columns, sort, filter]);
  if (rows.length === 0) return <p style={{ margin: 0, color: 'var(--chat-meta)' }}>{String(props.empty_text ?? 'Nothing to show.')}</p>;
  return (
    <>
      {props.filterable !== false && rows.length > 3 && (
        <input
          type="search"
          aria-label={`Filter ${title}`}
          placeholder="Filter"
          value={filter}
          onChange={e => setFilter(e.target.value)}
          style={{ marginBottom: 'var(--sp-2)', width: '100%', background: 'var(--sunken)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', padding: 'var(--sp-1) var(--sp-2)' }}
        />
      )}
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontVariantNumeric: 'tabular-nums' }}>
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr>
              {columns.map(c => {
                const active = sort?.key === c.key;
                return (
                  <th
                    key={c.key}
                    scope="col"
                    aria-sort={active ? (sort?.dir === 1 ? 'ascending' : 'descending') : 'none'}
                    style={{ textAlign: 'left', color: 'var(--chat-meta)', fontWeight: 500, padding: 'var(--sp-1)', borderBottom: '1px solid var(--border)' }}
                  >
                    {c.sortable ? (
                      <button
                        type="button"
                        onClick={() => setSort(s => (s?.key === c.key ? { key: c.key, dir: s.dir === 1 ? -1 : 1 } : { key: c.key, dir: 1 }))}
                        style={{ background: 'none', border: 0, color: 'inherit', font: 'inherit', cursor: 'pointer', padding: 0 }}
                      >
                        {c.label}
                        {active && (sort?.dir === 1
                          ? <ArrowUp size="1em" aria-hidden="true" />
                          : <ArrowDown size="1em" aria-hidden="true" />)}
                      </button>
                    ) : c.label}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={i}>
                {columns.map(c => (
                  <td key={c.key} style={{ padding: 'var(--sp-1)', borderBottom: '1px solid var(--border)', verticalAlign: 'top' }}>
                    {r[c.key] === null || r[c.key] === undefined ? 'Unavailable' : formatValue(r[c.key], c.format)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {typeof props.total === 'number' && props.total > rows.length && (
        <p style={{ margin: 'var(--sp-1) 0 0', color: 'var(--chat-meta)' }}>Showing {rows.length} of {props.total}.</p>
      )}
    </>
  );
}

interface Section { heading: string; body: string; citations: { label: string; ref: string; as_of?: string | null }[] }

export function ReportViewerBody({ props }: { props: Record<string, unknown> }) {
  const sections = (props.sections as Section[]) ?? [];
  return (
    <div style={{ display: 'grid', gap: 'var(--sp-2)' }}>
      {sections.map((s, i) => (
        <article key={i}>
          <h4 style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text)' }}>{s.heading}</h4>
          {/* Plain text only: a source's words are data, never markup. */}
          <p style={{ margin: 'var(--sp-1) 0', whiteSpace: 'pre-wrap' }}>{s.body}</p>
          {s.citations.map((c, j) => (
            <p key={j} style={{ margin: 0, color: 'var(--chat-meta)', fontSize: 'var(--fs-micro)' }}>
              [{j + 1}] {c.label} · {c.ref}{c.as_of ? ` · ${shortTime(c.as_of)}` : ''}
            </p>
          ))}
        </article>
      ))}
    </div>
  );
}
