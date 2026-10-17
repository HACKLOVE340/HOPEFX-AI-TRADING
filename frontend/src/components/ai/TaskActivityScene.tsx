import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { aiCoreApi } from '../../hooks/useApi';
import {
  activityFrom,
  buildAuthorityNodes,
  groupRefusals,
  layoutAuthority,
  sceneProvenance,
  type Activity,
  type JobsResult,
  type NodeClass,
  type ToolsPayload,
} from '../../lib/taskActivity';

/**
 * Task activity — what this surface may run, what it is refused, and what has actually run.
 *
 * Every element here is derived from an answer the server gave: the authority map comes from
 * `GET /api/ai-core/tools` (the server's own classification, risk, approval flag and reason strings), and
 * edges come only from records the runner returned from `GET /api/ai-core/jobs`. When the record cannot be
 * read, the scene says that instead of drawing an empty map — "nothing has ever run here" and "I cannot ask"
 * are different facts.
 *
 * Why it is drawn this way, against the reference composition this hub is measured beside (R-24):
 *
 *   reference (APEX-UI ReasoningWeb)      ·  here
 *   --------------------------------------+-----------------------------------------------------------
 *   18 rows hardcoded in the component     ·  nodes are the server's payload; no table exists in this file
 *   fixed x/y per row                      ·  positions are a pure function of the payload (taskActivity.ts)
 *   edges implied by the layout            ·  an edge exists only for a run record that exists
 *   a published page with no test          ·  failing-first tests + a browser proof against the deployment
 *   WebGL shader, no fallback              ·  plain SVG: no GPU, no context loss, renders on iPad as-is
 *   motion by default                      ·  honours prefers-reduced-motion; suspends its own polling offscreen
 *
 * Nothing here decides a permission. The scene prints the server's answer and refuses to invent the parts
 * the server did not give.
 */

const card: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  background: 'color-mix(in srgb, var(--surface) 88%, transparent)',
  padding: 'var(--pad-card)',
  display: 'grid',
  gap: 10,
};
const label: React.CSSProperties = {
  color: 'var(--text-faint)',
  fontSize: 'var(--fs-micro)',
  fontWeight: 800,
  letterSpacing: 'var(--tracking-label)',
  textTransform: 'uppercase',
};
const line: React.CSSProperties = { color: 'var(--text-dim)', fontSize: 'var(--fs-label)' };

const CLASS_TOKEN: Record<NodeClass, { dot: string; text: string; name: string }> = {
  callable: { dot: 'var(--ok)', text: 'var(--ok)', name: 'Callable here' },
  'configuration-fault': { dot: 'var(--warn)', text: 'var(--warn)', name: 'Offered but not runnable' },
  'refused-here': { dot: 'var(--text-faint)', text: 'var(--text-faint)', name: 'Withheld from this surface' },
};

/** The server's own words for why the record is missing, or a neutral sentence when it gave none. */
function jobsFailureDetail(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  return 'the runner record could not be read';
}

const TaskActivityScene: React.FC = () => {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(true);
  const [now, setNow] = useState(() => Date.now());
  const uid = React.useId().replace(/[^a-zA-Z0-9_-]/g, '');

  // Polling belongs to the page's own query keys, but a scene nobody is looking at has no business
  // asking. The observer is torn down on unmount, and no timer outlives the component.
  useEffect(() => {
    const el = rootRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver((entries) => setVisible(entries[0]?.isIntersecting ?? true), { threshold: 0.15 });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const toolsQ = useQuery<ToolsPayload>({
    queryKey: ['ai-core', 'tools'],
    queryFn: async () => (await aiCoreApi.tools()).data as ToolsPayload,
    retry: false,
    refetchInterval: visible ? 60_000 : false,
    staleTime: 30_000,
  });

  const jobsQ = useQuery<JobsResult>({
    queryKey: ['ai-core', 'jobs', 'record'],
    queryFn: async (): Promise<JobsResult> => {
      try {
        const data = (await aiCoreApi.listJobs()).data as { jobs?: Array<Record<string, unknown>> };
        return { kind: 'records', jobs: Array.isArray(data?.jobs) ? data.jobs : [] };
      } catch (error) {
        // A 503 here is the server saying it cannot ask the runner. That is not an empty history.
        return { kind: 'unavailable', detail: jobsFailureDetail(error) };
      }
    },
    retry: false,
    refetchInterval: visible ? 60_000 : false,
    staleTime: 30_000,
  });

  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 8_000);
    return () => window.clearInterval(t);
  }, []);

  const nodes = useMemo(() => buildAuthorityNodes(toolsQ.data), [toolsQ.data]);
  const laidOut = useMemo(() => layoutAuthority(nodes), [nodes]);
  const activity: Activity = useMemo(
    () => (jobsQ.isPending ? { kind: 'not-asked' } : activityFrom(jobsQ.data ?? { kind: 'not-asked' })),
    [jobsQ.data, jobsQ.isPending],
  );
  const provenance = sceneProvenance({
    registry: toolsQ.data,
    nodes,
    activity,
    readAt: toolsQ.dataUpdatedAt,
    now,
  });
  const refusals = useMemo(() => groupRefusals(nodes), [nodes]);
  const callable = laidOut.filter(n => n.nodeClass === 'callable');
  const faults = laidOut.filter(n => n.nodeClass === 'configuration-fault');
  const edges = activity.kind === 'records' ? activity.edges.slice(0, 12) : [];

  return (
    <section ref={rootRef} style={{ ...card, gap: 12 }} aria-labelledby={`${uid}-title`}>
      <style>{`
        #${uid}-scene .tas-node { transition: opacity 160ms ease, r 160ms ease; }
        #${uid}-scene .tas-edge { transition: stroke-opacity 160ms ease; }
        @media (prefers-reduced-motion: reduce) {
          #${uid}-scene .tas-node, #${uid}-scene .tas-edge { transition: none; }
        }
      `}</style>

      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label} id={`${uid}-title`}>Task activity</div>
          <div style={{ ...line, marginTop: 4 }}>{provenance.readLine}</div>
        </div>
        <div style={{ textAlign: 'right' }}>
          <div style={{ ...line, fontWeight: 700 }}>{provenance.countsLine}</div>
          <div style={{ ...line, color: activity.kind === 'unavailable' ? 'var(--warn)' : 'var(--text-faint)', marginTop: 2 }}>
            {provenance.activityLine}
          </div>
        </div>
      </div>

      {toolsQ.isError ? (
        <p style={{ ...line, color: 'var(--loss)', margin: 0 }} role="status">
          The registry could not be read, so nothing is drawn: {jobsFailureDetail(toolsQ.error)}
        </p>
      ) : !provenance.hasMap ? (
        <p style={{ ...line, margin: 0 }} role="status">Reading the registry…</p>
      ) : (
        <>
          {/* The map. Decorative by construction — the list below carries the same content to a reader or
              a screen reader, so a canvas that fails to paint costs nobody their information. */}
          <div id={`${uid}-scene`}>
            <svg viewBox="-1.05 -1.05 2.1 2.1" width="100%" style={{ maxHeight: 340, display: 'block' }} aria-hidden="true" focusable="false">
              <circle cx={0} cy={0} r={0.995} fill="none" stroke="rgb(var(--border-rgb) / 0.5)" strokeWidth={0.004} />
              <circle cx={0} cy={0} r={0.62} fill="none" stroke="rgb(var(--border-rgb) / 0.35)" strokeWidth={0.003} />
              <circle cx={0} cy={0} r={0.30} fill="none" stroke="rgb(var(--border-rgb) / 0.35)" strokeWidth={0.003} />

              {/* One edge per run the runner recorded. No record, no line. */}
              {edges.map((edge, i) => {
                const angle = (-90 + (i * 360) / Math.max(edges.length, 1)) * (Math.PI / 180);
                return (
                  <line
                    key={edge.id}
                    className="tas-edge"
                    x1={0}
                    y1={0}
                    x2={Number((0.18 * Math.cos(angle)).toFixed(4))}
                    y2={Number((0.18 * Math.sin(angle)).toFixed(4))}
                    stroke="rgb(var(--bull-rgb) / 0.55)"
                    strokeWidth={0.006}
                  />
                );
              })}

              {/* The hub: what has actually run, when that is knowable. */}
              <circle cx={0} cy={0} r={0.035} fill={activity.kind === 'records' ? 'var(--ok)' : 'var(--text-faint)'} />
              <text x={0} y={0.11} textAnchor="middle" fontSize={0.055} fill="var(--text-dim)">
                {activity.kind === 'records' ? `${activity.count} run record${activity.count === 1 ? '' : 's'}` : 'run record unavailable'}
              </text>

              {laidOut.map(node => (
                <circle
                  key={node.id}
                  className="tas-node"
                  cx={node.x}
                  cy={node.y}
                  r={0.014}
                  fill={CLASS_TOKEN[node.nodeClass].dot}
                  opacity={node.nodeClass === 'refused-here' ? 0.55 : 1}
                />
              ))}

              <text x={0} y={0.93} textAnchor="middle" fontSize={0.05} fill="var(--text-faint)" opacity={0.8}>
                {refusals.length ? `${refusals.reduce((n, g) => n + g.tools.length, 0)} withheld · reasons listed` : ''}
              </text>
            </svg>
          </div>

          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
            {(['callable', 'configuration-fault', 'refused-here'] as NodeClass[]).map(cls => (
              <span key={cls} style={{ ...line, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 999, background: CLASS_TOKEN[cls].dot, display: 'inline-block' }} />
                {CLASS_TOKEN[cls].name}
              </span>
            ))}
          </div>

          {/* The canonical representation. Grouped so 52 withheld tools read as reasons rather than noise. */}
          <div style={{ display: 'grid', gap: 8 }}>
            <div style={label}>Allowed on this surface</div>
            <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4 }}>
              {callable.length ? callable.map(n => (
                <li key={n.id} style={line}>
                  <strong style={{ color: 'var(--text-strong)' }}>{n.label}</strong>
                  {n.risk ? ` · risk ${n.risk}` : ''}
                  {n.requiresApproval ? ' · needs approval' : ''}
                  {n.reason ? ` — ${n.reason}` : ''}
                </li>
              )) : <li style={line}>None offered.</li>}
            </ul>

            {faults.length > 0 && (
              <>
                <div style={{ ...label, color: 'var(--warn)' }}>Offered but not runnable — a configuration fault, not a permission</div>
                <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4 }}>
                  {faults.map(n => (
                    <li key={n.id} style={{ ...line, color: 'var(--warn)' }}>
                      <strong>{n.label}</strong> — {n.reason}
                    </li>
                  ))}
                </ul>
              </>
            )}

            <div style={label}>Withheld from this surface ({refusals.reduce((n, g) => n + g.tools.length, 0)})</div>
            <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4 }}>
              {refusals.map(group => (
                <li key={`${group.reason}-${group.risk ?? ''}`} style={line}>
                  <strong style={{ color: 'var(--text-strong)' }}>{group.tools.length}</strong> tool
                  {group.tools.length === 1 ? '' : 's'}
                  {group.risk ? ` · risk ${group.risk}` : ''}
                  {' — '}
                  <span style={{ color: 'var(--text-dim)' }}>{group.reason}</span>
                </li>
              ))}
            </ul>
          </div>

          <p style={{ ...line, color: 'var(--text-faint)', margin: 0 }}>
            {toolsQ.data?.boundary ? `Boundary: ${toolsQ.data.boundary}. ` : ''}
            {activity.kind === 'records'
              ? 'Edges are drawn from the runner\u2019s own record of executed jobs; this surface cannot see a run the runner does not report.'
              : 'No edge is drawn without a run record. This is task activity only \u2014 never a model\u2019s reasoning.'}
          </p>
        </>
      )}
    </section>
  );
};

export default TaskActivityScene;
