/**
 * Risk & Governance and Replay & Backtest.
 *
 * Both workspaces are honest navigation: the controls they describe are owned
 * by their own surfaces (/risk, /transparency, /replay, /walk-forward), and
 * this panel prints measured posture and the lock state instead of offering
 * selectors that change nothing. Capital actions stay locked in paper mode.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { ExternalLink } from 'lucide-react';
import { panel, label } from '../console';
import type { SourceSnapshot, SafeOverview, Workspace } from '../console';

// ── Risk & Governance / Replay: honest navigation, no dead selectors ────────

const GovernanceBody: React.FC<{ workspace: Workspace; degraded: boolean; safe: SourceSnapshot<SafeOverview> }> = ({ workspace, degraded, safe }) => {
  const config: Record<string, { title: string; description: string; links: Array<[string, string]> }> = {
    'Risk & Governance': { title: 'Risk and governance controls', description: 'Review kill switch, stale-model, drift, exposure, VaR/CVaR, Kelly sizing, prop-firm policy, broker connectivity, and paper/live gates.', links: [['Risk dashboard', '/risk'], ['Transparency', '/transparency'], ['Route permissions', '/observability']] },
    'Replay & Backtest': { title: 'Replay and backtest workspace', description: 'Historical window, market source, event speed, strategy set, and agent set are configured on the Replay surface itself — its controls are real there. Measured runs you launch from Strategy Lab land in the stored-run list.', links: [['Replay', '/replay'], ['Walk-forward', '/walk-forward'], ['A/B experiments', '/ab-testing']] },
  };
  const fallbackConfig = { title: 'Risk and governance controls', description: 'Review kill switch, stale-model, drift, exposure, VaR/CVaR, Kelly sizing, prop-firm policy, broker connectivity, and paper/live gates.', links: [['Risk dashboard', '/risk'], ['Transparency', '/transparency'], ['Route permissions', '/observability']] as Array<[string, string]> };
  const current = config[workspace] ?? fallbackConfig;
  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>{workspace}</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>{current.title}</h2>
    <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6 }}>{current.description}</p>
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
      {current.links.map(([action, href]) => <Link key={action} to={href} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>{action}<ExternalLink size={12} /></Link>)}
      <button type="button" disabled title={safe.data?.paper_mode ? 'Capital actions are locked because the platform measures paper mode engaged' : 'Capital action state unmeasured'} style={{ padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'not-allowed' }}>{degraded ? 'Blocked: source degraded' : 'Capital action locked in paper mode'}</button>
    </div>
  </section>;
};

const GovernanceWorkspace: React.FC<{ degraded: boolean; safe: SourceSnapshot<SafeOverview> }> = ({ degraded, safe }) =>
  <GovernanceBody workspace="Risk & Governance" degraded={degraded} safe={safe} />;

const ReplayWorkspace: React.FC<{ degraded: boolean; safe: SourceSnapshot<SafeOverview> }> = ({ degraded, safe }) =>
  <GovernanceBody workspace="Replay & Backtest" degraded={degraded} safe={safe} />;

export default GovernanceWorkspace;
export { ReplayWorkspace };
