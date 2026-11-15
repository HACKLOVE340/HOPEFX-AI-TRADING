/**
 * components/ai/CouncilPanel.tsx — the AI Core council, drawn as a 2D reasoning web.
 *
 * Layout reference: APEX-UI's ReasoningWeb (MIT, pin a8732fad1078a809cadfa810cb0d89cf4445dbed):
 * a central node, agents on a ring, and each agent lit when it has something to say.
 * This is a re-implementation in React and SVG. No code is copied.
 *
 * What the picture shows is only what the server measured:
 *  - a node's colour is its stance: concern, clear, or unknown (not measured);
 *  - an unknown node is dashed and dim, and is never drawn as clear;
 *  - the centre is the synthesis, with every disagreement listed beside it.
 */

import { useQuery } from '@tanstack/react-query';
import { aiCoreApi } from '../../hooks/useApi';
import './CouncilPanel.css';

export interface CouncilReading {
  department: string;
  action: string;
  /** `no_rule`: measured, but the council has no rule to read it as a vote yet. Not a gap. */
  stance: 'concern' | 'clear' | 'unknown' | 'no_rule';
  severity: 'info' | 'warning' | 'critical';
  summary: string;
  /** The question this reading answers. Only same-topic readings can contradict. */
  topic?: string;
}

export interface CouncilSynthesis {
  headline: string;
  severity: string;
  confidence: number;
  disagreements: string[];
  unresolved: string[];
  unmapped?: string[];
  contributing: string[];
}

const STANCE_LABEL: Record<CouncilReading['stance'], string> = {
  concern: 'concern',
  clear: 'clear',
  unknown: 'not measured',
  no_rule: 'no rule yet',
};

export interface CouncilBody {
  subject: string;
  readings: CouncilReading[];
  counts: Record<string, number>;
  synthesis: CouncilSynthesis | null;
  cached?: boolean;
  error?: string;
}

const LABEL: Record<string, string> = {
  risk_compliance: 'Risk & Compliance',
  markets_execution: 'Markets & Execution',
  research_intelligence: 'Research & Intelligence',
  data_ops: 'Data Ops',
  system_ops: 'System Ops',
  memory_ops: 'Memory',
  platform_engineering: 'Platform Engineering',
};

const SIZE = 420;
const CX = SIZE / 2;
const CY = SIZE / 2;
const RING = 150;

/** Positions for n nodes on a ring, starting at the top. Pure, so it can be tested. */
export function ringPositions(n: number): { x: number; y: number }[] {
  return Array.from({ length: n }, (_, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(n, 1);
    return { x: CX + RING * Math.cos(angle), y: CY + RING * Math.sin(angle) };
  });
}

function stanceClass(stance: CouncilReading['stance']): string {
  return `council-node council-node--${stance}`;
}

export const CouncilPanel: React.FC = () => {
  const council = useQuery<CouncilBody>({
    queryKey: ['ai-core', 'council'],
    queryFn: async () => (await aiCoreApi.council()).data,
    refetchInterval: 60_000,
    retry: false,
  });

  if (council.isLoading) {
    return <p className="council-status" role="status">The council is reading the platform…</p>;
  }
  if (council.isError || !council.data) {
    return <p className="council-status" role="alert">The council could not be read. Nothing is shown as measured.</p>;
  }
  const body = council.data;
  if (body.error) {
    return <p className="council-status" role="alert">The council is unavailable right now. Nothing is shown as measured.</p>;
  }

  const positions = ringPositions(body.readings.length);
  const synth = body.synthesis;
  const centreSeverity = synth?.severity ?? 'info';

  return (
    <section className="council" aria-labelledby="council-title">
      <h2 id="council-title" className="council-title">AI council</h2>
      <p className="council-note">
        Each node is a department reading the platform through a read-only action. A grey dashed node could not
        be measured: it is not a vote, and it is not clear. A solid grey node was measured, but the council has no
        rule to read it as a vote yet.
        {body.cached ? ' Showing a reading from the last minute.' : ''}
      </p>

      <div className="council-body">
        <svg
          className="council-web"
          viewBox={`0 0 ${SIZE} ${SIZE}`}
          role="img"
          aria-label={`Council: ${body.counts.concern ?? 0} concern, ${body.counts.clear ?? 0} clear, ${body.counts.unknown ?? 0} not measured, ${body.counts.no_rule ?? 0} measured with no rule yet`}
        >
          <circle className="council-orbit" cx={CX} cy={CY} r={RING} />
          {body.readings.map((r, i) => {
            const p = positions[i] ?? { x: CX, y: CY };
            return (
              <line
                key={`spoke-${r.department}-${r.action}`}
                className={`council-spoke council-spoke--${r.stance}`}
                x1={CX}
                y1={CY}
                x2={p.x}
                y2={p.y}
              />
            );
          })}
          <g className={`council-core council-core--${centreSeverity}`}>
            <circle cx={CX} cy={CY} r={46} />
            <text x={CX} y={CY - 4} textAnchor="middle">Synthesis</text>
            <text x={CX} y={CY + 14} textAnchor="middle" className="council-core-sub">
              {synth ? `${Math.round(synth.confidence * 100)}% confidence` : 'no verdict'}
            </text>
          </g>
          {body.readings.map((r, i) => {
            const p = positions[i] ?? { x: CX, y: CY };
            return (
              <g key={`node-${r.department}-${r.action}`} className={stanceClass(r.stance)} transform={`translate(${p.x} ${p.y})`}>
                <circle r={22} />
                <title>{`${LABEL[r.department] ?? r.department}: ${r.summary}`}</title>
              </g>
            );
          })}
        </svg>

        <div className="council-side">
          {synth && (
            <div className="council-verdict" data-severity={synth.severity}>
              <strong>{synth.headline}</strong>
              <p className="council-subhead">
                Confidence is agreement among the readings that took a stance, lowered by each measurement that is
                missing. {(body.counts.concern ?? 0) + (body.counts.clear ?? 0)} of {body.readings.length} readings took a stance.
              </p>
              {synth.disagreements.length > 0 ? (
                <>
                  <p className="council-subhead">Disagreements, kept visible</p>
                  <ul>
                    {synth.disagreements.map((d) => <li key={d}>{d}</li>)}
                  </ul>
                </>
              ) : (body.counts.concern ?? 0) > 0 ? (
                // An absent section reads as a section that failed to load. A
                // concern nobody contradicted is a fact worth stating: the
                // disagreement list is empty because no two readings answered
                // the same question, not because nobody looked.
                <p className="council-subhead">
                  Concerns raised, but no department contradicted another on the same question.
                </p>
              ) : null}
              {synth.unresolved.length > 0 && (
                <p className="council-subhead">
                  Not measured: {Array.from(new Set(synth.unresolved)).map((d) => LABEL[d] ?? d).join(', ')}
                </p>
              )}
              {(synth.unmapped ?? []).length > 0 && (
                <p className="council-subhead">
                  Measured, no council rule yet: {Array.from(new Set(synth.unmapped ?? [])).map((d) => LABEL[d] ?? d).join(', ')}
                </p>
              )}
            </div>
          )}
          <ul className="council-readings" aria-label="Department readings">
            {body.readings.map((r) => (
              <li key={`row-${r.department}-${r.action}`} data-stance={r.stance}>
                <span className="council-chip">{STANCE_LABEL[r.stance] ?? r.stance}</span>
                <span className="council-dept">
                  {LABEL[r.department] ?? r.department}
                  <span className="council-action"> · {r.action}</span>
                </span>
                <span className="council-summary">{r.summary}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
};

export default CouncilPanel;
