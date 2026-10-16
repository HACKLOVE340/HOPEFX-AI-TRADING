/**
 * Approvals — the human-review gate, printed from /safe-platform/overview.
 *
 * When the overview is not ready the panel says so and assumes nothing pending
 * or clear; promotion and execution stay on the AI Operations surface.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { ExternalLink } from 'lucide-react';
import { Metric, panel, label } from '../console';
import type { SourceSnapshot, SafeOverview } from '../console';

// ── Approvals + Operations: real safe-platform lifecycle ────────────────────

const ApprovalsWorkspace: React.FC<{ safe: SourceSnapshot<SafeOverview> }> = ({ safe }) => {
  const overview = safe.data;
  const capabilityEntries = Object.entries(overview?.capabilities ?? {});
  const enabled = capabilityEntries.filter(([, on]) => on).length;
  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>Approvals</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Approval queue — measured state</h2>
    {safe.status !== 'ready' ? <p style={{ color: 'var(--degraded)', fontSize: 'var(--fs-body)' }}>Safe-platform overview is {safe.status}; approval state cannot be measured right now. Nothing is assumed pending or clear.</p> : <>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
        <Metric name="Pending proposals" value={String(overview?.pending_proposals ?? 0)} sub="from /safe-platform/overview" status={(overview?.pending_proposals ?? 0) > 0 ? 'amber' : 'green'} />
        <Metric name="Human approval" value={overview?.human_approval_required ? 'Required' : 'Not required'} sub="measured policy state" status={overview?.human_approval_required ? 'green' : 'amber'} />
        <Metric name="Capabilities on" value={`${enabled}/${capabilityEntries.length}`} sub="safe-platform capability map" status="blue" />
        <Metric name="Paper mode" value={overview?.paper_mode ? 'Engaged' : 'DISENGAGED'} sub="capital lock state" status={overview?.paper_mode ? 'green' : 'red'} />
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6, marginTop: 12 }}>Human review is required for promotion, live enablement, repair, rollback, and settlement exceptions. The proposal lifecycle (plan → approve → execute) operates on the AI Operations surface; this panel prints its measured state.</p>
    </>}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
      <Link to="/ai-operations" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', borderRadius: 7, backgroundColor: 'var(--link)', color: 'var(--accent-ink)', fontSize: 'var(--fs-label)', fontWeight: 900, textDecoration: 'none' }}>Open the proposal lifecycle<ExternalLink size={12} /></Link>
      <Link to="/audit" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Audit trail<ExternalLink size={12} /></Link>
      <Link to="/ab-testing" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Strategy approvals<ExternalLink size={12} /></Link>
    </div>
  </section>;
};

export default ApprovalsWorkspace;
