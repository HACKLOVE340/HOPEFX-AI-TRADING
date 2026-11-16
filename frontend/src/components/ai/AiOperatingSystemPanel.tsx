import React from 'react';
import { AlertTriangle, Bot, Brain, CheckCircle2, Database, GitBranch, Network, ShieldCheck } from 'lucide-react';
import { EmptyState, ErrorBanner } from '../../components';
import { PanelSkeleton } from '../ui/Skeleton';

/**
 * The AI Operating System, as an operator sees it.
 *
 * Four rules, the same ones `api/ai_os.py` documents:
 *
 * 1. **Nothing is invented.** Every count here is read from the engine.
 *    A subsystem that failed reports its own error in its own card; the
 *    other cards keep working. A dashboard that 500s hides the nine
 *    panels that were fine.
 * 2. **Authority is shown, not implied.** Exactly one agent may
 *    authorise and it may not act. If that ever stopped being true this
 *    panel would say so rather than showing a tidy list of eight peers.
 * 3. **Prototyped is not available.** A capability the engine declares
 *    but has not earned is rendered as `prototyped`. The count of
 *    *available* capabilities starts at zero and this panel says why
 *    rather than implying the eight rows are operational.
 * 4. **Approval is a queue, not a button.** Anything the engine refuses
 *    to do alone is listed with what it is waiting for. No control here
 *    can approve it — approval lives where approval already exists.
 */

export interface AiOsAgent {
  role: string;
  name: string;
  description: string;
  capabilities: string[];
  permitted_tools: string[];
  can_execute: boolean;
  status: string;
  department: string | null;
}

export interface AiOsSection {
  available?: boolean;
  error?: string;
}

export interface AiOsStatusData {
  available: boolean;
  agents: AiOsAgent[];
  summary: {
    agents: number;
    tool_bus_attached: boolean;
    missions_run: number;
    knowledge: { node_count: number; edge_count: number; verified_count: number; contradiction_count: number };
    experience: { outcomes: number; lessons: number; playbook_entries: number; success_rate: number };
    world: { beliefs: number; stale_beliefs: number; synthetic_markets: number; unavailable_capabilities: string[] };
    capabilities: { capabilities: number; by_maturity: Record<string, number>; available: string[]; gaps: number; open_proposals: number };
    blue_team: { controls_assessed: number; coverage_ratio: number; absent_controls: number };
    finetune_jobs: number;
  } & AiOsSection;
  knowledge: AiOsSection;
  experience: AiOsSection;
  world: AiOsSection;
  world_issues: string[];
  capabilities: AiOsSection;
  blue_team: AiOsSection;
  missions_run: number;
  tool_bus_attached: boolean;
}

export interface AiOsMission {
  mission: string;
  objective: string;
  duration_ms: number;
  findings: string[];
  recommendations: string[];
  verification: { challenges?: string[]; confidence?: number; status?: string };
  lessons: string[];
  gaps_noted: string[];
  knowledge_added: string[];
  issues: string[];
  approval_required: string[];
  agents_used: string[];
}

type Props = {
  status?: AiOsStatusData;
  missions?: AiOsMission[];
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
};

const card: React.CSSProperties = {
  background: 'color-mix(in srgb, var(--surface) 88%, transparent)',
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: 'var(--pad-card)',
};
const label: React.CSSProperties = {
  color: 'var(--text-faint)',
  fontSize: 'var(--fs-micro)',
  fontWeight: 800,
  letterSpacing: 'var(--tracking-label)',
  textTransform: 'uppercase',
};
const figure: React.CSSProperties = { fontSize: 'var(--fs-head)', color: 'var(--text-strong)' };
const explain: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' };

/** A section that failed says so in place, rather than blanking the panel. */
const SectionFailure: React.FC<{ name: string; error: string }> = ({ name, error }) => (
  <div style={{ ...card, borderColor: 'var(--failed)' }}>
    <div style={{ ...label, color: 'var(--failed)' }}>{name}</div>
    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-4)' }}>
      This section could not be read: <code>{error}</code>
    </div>
  </div>
);

export const AiOperatingSystemPanel: React.FC<Props> = ({ status, missions, isLoading, isError, onRetry }) => {
  if (isLoading) return <PanelSkeleton />;
  if (isError) {
    return (
      <>
        <ErrorBanner
          level="error"
          message="Could not load the AI operating system. This panel is showing no assumed health."
        />
        <button type="button" onClick={onRetry} style={{ marginTop: 'var(--space-10)', minHeight: 44 }}>
          Retry
        </button>
      </>
    );
  }
  if (!status) {
    return (
      <EmptyState
        icon={Database}
        title="No operating-system state returned"
        description="The engine has produced no state to display."
      />
    );
  }

  const summary = status.summary ?? ({} as AiOsStatusData['summary']);
  const authors = (status.agents ?? []).filter((a) => a.can_execute);
  const authorityIsNarrow = authors.length === 1 && authors[0]?.role === 'orchestrator';
  const availableCaps = summary.capabilities?.available ?? [];
  const byMaturity = summary.capabilities?.by_maturity ?? {};
  const approvalQueue = (missions ?? []).flatMap((m) =>
    (m.approval_required ?? []).map((item) => ({ mission: m.mission, item })),
  );

  return (
    <div style={{ display: 'grid', gap: 'var(--space-12)' }}>
      <div style={{ ...card, display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-start' }}>
        {authorityIsNarrow ? (
          <CheckCircle2 color="var(--ok)" size={20} aria-hidden />
        ) : (
          <AlertTriangle color="var(--failed)" size={20} aria-hidden />
        )}
        <div>
          <strong style={{ color: authorityIsNarrow ? 'var(--ok)' : 'var(--failed)' }}>
            {authorityIsNarrow
              ? 'One agent may authorise; it may not act'
              : `Authority boundary is not what it should be — ${authors.length} agent(s) hold execution authority`}
          </strong>
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-4)' }}>
            {status.agents?.length ?? 0} specialist agents · tool bus {status.tool_bus_attached ? 'attached' : 'not attached'} ·{' '}
            {status.missions_run} mission(s) run in this process
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 'var(--space-10)' }}>
        <div style={card}>
          <div style={label}>Knowledge nodes</div>
          <strong style={figure}>{summary.knowledge?.node_count ?? 0}</strong>
          <div style={explain}>
            {summary.knowledge?.verified_count ?? 0} verified · {summary.knowledge?.contradiction_count ?? 0} contradiction(s)
          </div>
        </div>
        <div style={card}>
          <div style={label}>Outcomes recorded</div>
          <strong style={figure}>{summary.experience?.outcomes ?? 0}</strong>
          <div style={explain}>
            {summary.experience?.lessons ?? 0} lesson(s) · {summary.experience?.playbook_entries ?? 0} playbook entr(ies)
          </div>
        </div>
        <div style={card}>
          <div style={label}>Capabilities available</div>
          <strong style={{ ...figure, color: availableCaps.length === 0 ? 'var(--degraded)' : 'var(--text-strong)' }}>
            {availableCaps.length}
          </strong>
          <div style={explain}>
            {summary.capabilities?.capabilities ?? 0} declared ·{' '}
            {Object.entries(byMaturity)
              .map(([state, count]) => `${count} ${state}`)
              .join(', ') || 'none'}
          </div>
        </div>
        <div style={card}>
          <div style={label}>Blue-team coverage</div>
          <strong style={figure}>{Math.round((summary.blue_team?.coverage_ratio ?? 0) * 100)}%</strong>
          <div style={explain}>
            {summary.blue_team?.absent_controls ?? 0} absent of {summary.blue_team?.controls_assessed ?? 0} assessed
          </div>
        </div>
      </div>

      {/* Prototyped is not available. Saying only "8 capabilities" would read as "8 working". */}
      {availableCaps.length === 0 && (summary.capabilities?.capabilities ?? 0) > 0 ? (
        <div style={{ ...card, borderColor: 'var(--degraded)' }}>
          <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-8)' }}>
            <AlertTriangle size={16} color="var(--degraded)" aria-hidden />
            <strong style={{ color: 'var(--text-strong)' }}>Nothing is established yet, and that is the intended state</strong>
          </div>
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
            Every declared capability is <code>prototyped</code>. A capability only becomes available once it has
            real use evidence at ≥0.8 reliability <em>and</em> a recorded approval. The engine cannot promote its own
            capabilities, so this number is expected to start at zero.
          </div>
        </div>
      ) : null}

      <div style={card}>
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-8)' }}>
          <Bot size={16} color="var(--accent)" aria-hidden />
          <strong style={{ color: 'var(--text-strong)' }}>Agent network</strong>
        </div>
        {status.agents?.length ? (
          <div style={{ display: 'grid', gap: 'var(--space-8)' }}>
            {status.agents.map((agent) => (
              <div
                key={agent.role}
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'minmax(120px, 1fr) minmax(140px, 1.2fr) minmax(120px, 1fr)',
                  gap: 'var(--space-8)',
                  alignItems: 'center',
                  borderTop: '1px solid var(--hairline)',
                  paddingTop: 'var(--space-8)',
                }}
              >
                <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{agent.role}</span>
                <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
                  {agent.department ?? 'cross-departmental'}
                </span>
                <span
                  style={{
                    color: agent.can_execute ? 'var(--degraded)' : 'var(--text-faint)',
                    fontSize: 'var(--fs-micro)',
                  }}
                >
                  {agent.can_execute ? 'may authorise' : 'advisory only'}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div style={{ color: 'var(--text-faint)' }}>No agents were returned.</div>
        )}
      </div>

      {!('error' in (status.world ?? {})) && status.world_issues?.length ? (
        <div style={{ ...card, borderColor: 'var(--degraded)' }}>
          <div style={{ ...label, marginBottom: 'var(--space-8)' }}>World model — needs revalidation</div>
          <ul style={{ margin: 0, paddingLeft: 'var(--space-18)', color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>
            {status.world_issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div style={card}>
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-8)' }}>
          <ShieldCheck size={16} color="var(--accent)" aria-hidden />
          <strong style={{ color: 'var(--text-strong)' }}>Awaiting owner approval</strong>
        </div>
        {approvalQueue.length === 0 ? (
          <div style={{ color: 'var(--ok)', fontSize: 'var(--fs-label)' }}>
            Nothing is waiting. The engine has not asked to exceed its boundary.
          </div>
        ) : (
          <ul style={{ margin: 0, paddingLeft: 'var(--space-18)', color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>
            {approvalQueue.slice(0, 10).map((entry) => (
              <li key={`${entry.mission}-${entry.item}`}>{entry.item}</li>
            ))}
          </ul>
        )}
        <div style={{ ...explain, marginTop: 'var(--space-8)' }}>
          This panel cannot approve any of these. Approval lives where approval already exists.
        </div>
      </div>

      <div style={card}>
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-8)' }}>
          <Network size={16} color="var(--accent)" aria-hidden />
          <strong style={{ color: 'var(--text-strong)' }}>Recent missions</strong>
        </div>
        {missions?.length ? (
          <div style={{ display: 'grid', gap: 'var(--space-10)' }}>
            {missions.slice(0, 5).map((mission) => (
              <div key={mission.mission} style={{ borderTop: '1px solid var(--hairline)', paddingTop: 'var(--space-8)' }}>
                <div style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{mission.mission}</div>
                <div style={{ ...explain, marginTop: 'var(--space-4)' }}>
                  {mission.agents_used?.length ?? 0} agent runs · {mission.findings?.length ?? 0} findings ·{' '}
                  {mission.recommendations?.length ?? 0} recommendations · verification{' '}
                  {mission.verification?.status ?? 'not run'}
                </div>
                {mission.verification?.challenges?.length ? (
                  <ul style={{ margin: '6px 0 0', paddingLeft: 'var(--space-18)', color: 'var(--degraded)', fontSize: 'var(--fs-micro)' }}>
                    {mission.verification.challenges.slice(0, 3).map((challenge) => (
                      <li key={challenge}>{challenge}</li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ))}
          </div>
        ) : (
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>
            No mission has run in this process yet. Findings appear here once one has.
          </div>
        )}
      </div>

      {/* Section-level failures, stated rather than smoothed over. */}
      {(
        [
          ['Knowledge', status.knowledge],
          ['Experience', status.experience],
          ['World model', status.world],
          ['Capabilities', status.capabilities],
          ['Blue-team', status.blue_team],
        ] as Array<[string, AiOsSection | undefined]>
      )
        .filter(([, section]) => section && section.available === false && section.error)
        .map(([name, section]) => (
          <SectionFailure key={name} name={name} error={section?.error ?? ''} />
        ))}

      <div style={{ ...card, display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
        <GitBranch size={14} color="var(--text-faint)" aria-hidden />
        <span style={explain}>
          Read-only. Ten endpoints under <code>/api/ai-os</code>, superadmin only, because the knowledge graph is
          cross-operator. Nothing on this panel executes.
        </span>
      </div>
    </div>
  );
};

export default AiOperatingSystemPanel;
