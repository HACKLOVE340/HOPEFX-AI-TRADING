/**
 * Role workspace shell and the six prototype workspaces.
 *
 * Layout-only skeletons. No figure in this file is real. Every value is a
 * dash with a stated state, so nothing here can be mistaken for market data
 * or account data. The shell does not fetch anything.
 *
 * Order of every workspace: mode and freshness first, then the primary
 * metrics, then the working area (lists, chart slot), then evidence, then
 * actions. Signals and AI output come after evidence, never before it.
 */

import React, { useState } from 'react';
import {
  ActionPanel,
  DetailDrawer,
  EntityList,
  EvidencePanel,
  MetricCard,
  StatusBanner,
  glass,
  type EntityRow,
  type ResultState,
} from './primitives';

export type WorkspaceId = 'trader' | 'analyst' | 'risk-ops' | 'admin' | 'account' | 'community';

export interface WorkspaceDef {
  id: WorkspaceId;
  name: string;
  role: string;
  goal: string;
}

export const WORKSPACES: WorkspaceDef[] = [
  { id: 'trader', name: 'Trader', role: 'Trader', goal: 'Chart, order and position in one screen' },
  { id: 'analyst', name: 'Analyst', role: 'Analyst', goal: 'Models, backtests and evidence before any signal' },
  { id: 'risk-ops', name: 'Risk & Ops', role: 'Risk / Ops', goal: 'Limits, headroom, incidents and feed health' },
  { id: 'admin', name: 'Admin', role: 'Admin', goal: 'Users, roles and configuration with an audit trail' },
  { id: 'account', name: 'Account', role: 'Any signed-in user', goal: 'Profile, security, billing and sessions' },
  { id: 'community', name: 'Community', role: 'Any signed-in user', goal: 'Shared ideas, kept apart from signals' },
];

/** Mode badge. Paper and live must be impossible to miss. */
export const ModeBadge: React.FC<{ mode: 'paper' | 'live' | 'unknown' }> = ({ mode }) => {
  const label = mode === 'paper' ? 'PAPER' : mode === 'live' ? 'LIVE' : 'MODE UNKNOWN';
  const color = mode === 'live' ? 'var(--loss)' : mode === 'paper' ? 'var(--gain)' : 'var(--warn)';
  return (
    <span
      role="status"
      aria-label={`Trading mode: ${label}`}
      style={{ display: 'inline-flex', alignItems: 'center', minHeight: 28, padding: '0 10px', borderRadius: 999, border: `1px solid ${color}`, color, fontWeight: 800, fontSize: 'var(--fs-label)', letterSpacing: 0.6 }}
    >
      {label}
    </span>
  );
};

export const WorkspaceShell: React.FC<{
  def: WorkspaceDef;
  mode: 'paper' | 'live' | 'unknown';
  strip?: React.ReactNode;
  children: React.ReactNode;
}> = ({ def, mode, strip, children }) => (
  <div data-testid="workspace-shell" data-workspace={def.id} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
    <header style={{ ...glass, padding: '12px 16px', display: 'flex', alignItems: 'center', gap: 'var(--space-12)', flexWrap: 'wrap' }}>
      <div style={{ flex: '1 1 260px', minWidth: 0 }}>
        <h2 style={{ margin: 0, fontSize: 'var(--fs-title)', color: 'var(--text-strong)' }}>{def.name} workspace</h2>
        <p style={{ margin: '2px 0 0', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
          {def.goal}. Visible to: {def.role}
        </p>
      </div>
      <ModeBadge mode={mode} />
    </header>
    {strip && (
      <div role="region" aria-label="Status strip" style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>{strip}</div>
    )}
    {children}
  </div>
);

const grid = (min = 180): React.CSSProperties => ({
  display: 'grid', gap: 'var(--space-10)', gridTemplateColumns: `repeat(auto-fit, minmax(${min}px, 1fr))`,
});

/** Layout-only placeholder for a chart or table area. Says what it will show. */
const Slot: React.FC<{ label: string; height?: number }> = ({ label, height = 180 }) => (
  <div
    role="img"
    aria-label={`${label} placeholder, no data`}
    style={{
      ...glass, height, display: 'flex', alignItems: 'center', justifyContent: 'center',
      color: 'var(--text-dim)', fontSize: 'var(--fs-label)', textAlign: 'center', padding: 'var(--space-12)',
      backgroundImage: 'linear-gradient(var(--border) 1px, transparent 1px), linear-gradient(90deg, var(--border) 1px, transparent 1px)',
      backgroundSize: '44px 44px', backgroundBlendMode: 'normal',
    }}
  >
    {label}: no data loaded
  </div>
);

/** A workspace body. Each role renders its own sections using the same primitives. */
export const WorkspaceBody: React.FC<{ id: WorkspaceId }> = ({ id }) => {
  const [openRow, setOpenRow] = useState<EntityRow | null>(null);
  const [result, setResult] = useState<ResultState>('idle');
  const close = () => setOpenRow(null);
  const sampleRows: EntityRow[] = [];
  const drawer = (
    <DetailDrawer open={openRow !== null} title={openRow?.primary ?? 'Detail'} onClose={close}>
      <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
        Detail would show the record, its source and its audit history here.
      </p>
    </DetailDrawer>
  );

  switch (id) {
    case 'trader':
      return (
        <>
          <StatusBanner tone="warn" title="No live feed">
            Prices shown are not market quotes. Trading in this view stays in paper mode.
          </StatusBanner>
          <div style={grid(150)}>
            <MetricCard label="Balance" state="unavailable" />
            <MetricCard label="Equity" state="unavailable" />
            <MetricCard label="Daily P&L" state="unavailable" />
            <MetricCard label="Open trades" state="none" />
          </div>
          <div style={{ display: 'grid', gap: 'var(--space-12)', gridTemplateColumns: 'minmax(0,2fr) minmax(260px,1fr)' }}>
            <Slot label="Chart" height={320} />
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
              <EvidencePanel title="Signal" source="none connected" />
              <ActionPanel
                title="Order"
                scope="Paper account only"
                expectedEffect="Creates a paper order. Nothing is sent to a broker."
                risk="Paper fills use synthetic prices"
                disabledReason="Prototype: order submission is not wired."
                result={result}
                onConfirm={() => setResult('refused')}
              />
            </div>
          </div>
          <div style={grid(260)}>
            <EntityList title="Positions" rows={sampleRows} emptyTitle="No open positions" emptyText="Positions appear here after a paper fill." onOpen={setOpenRow} />
            <EntityList title="Orders" rows={sampleRows} emptyTitle="No orders today" emptyText="Orders you submit appear here with their result." onOpen={setOpenRow} />
          </div>
          {drawer}
        </>
      );

    case 'analyst':
      return (
        <>
          <StatusBanner tone="info" title="Research only">
            Model output here is evidence for review. It does not place orders.
          </StatusBanner>
          <div style={grid(170)}>
            <MetricCard label="Out-of-sample accuracy" state="unavailable" sub="Threshold not set" />
            <MetricCard label="Backtest Sharpe" state="unavailable" />
            <MetricCard label="Models approved" state="none" />
          </div>
          <div style={grid(280)}>
            <EntityList title="Models" rows={sampleRows} emptyTitle="No models registered" emptyText="Registered models appear with their evaluation evidence." onOpen={setOpenRow} />
            <EntityList title="Backtests" rows={sampleRows} emptyTitle="No backtests run" emptyText="Run a backtest to see its metrics and assumptions." onOpen={setOpenRow} />
          </div>
          <EvidencePanel title="Evidence for the selected model" source="model registry">
            <Slot label="Calibration and drift" height={160} />
          </EvidencePanel>
          {drawer}
        </>
      );

    case 'risk-ops':
      return (
        <>
          <StatusBanner tone="warn" title="Risk gate closed">
            Trading is blocked until the gate reports headroom. This is the state today.
          </StatusBanner>
          <div style={grid(170)}>
            <MetricCard label="Headroom" state="unavailable" />
            <MetricCard label="Drawdown" state="unavailable" />
            <MetricCard label="Feed age" state="unavailable" />
            <MetricCard label="Open incidents" state="none" />
          </div>
          <div style={grid(280)}>
            <EntityList title="Limits" rows={sampleRows} emptyTitle="No limits loaded" emptyText="Limits come from the risk configuration." onOpen={setOpenRow} />
            <EntityList title="Incidents" rows={sampleRows} emptyTitle="No open incidents" emptyText="Incidents from the reliability monitor appear here." onOpen={setOpenRow} />
          </div>
          <ActionPanel
            title="Halt trading"
            scope="Whole account"
            expectedEffect="Stops new paper orders. Open paper positions stay open."
            risk="Reversible only by an admin"
            disabledReason="Prototype: halt control is not wired."
            result={result}
            onConfirm={() => setResult('refused')}
          />
          {drawer}
        </>
      );

    case 'admin':
      return (
        <>
          <StatusBanner tone="info" title="Changes are audited">
            Every change records who made it, when, and the before and after values.
          </StatusBanner>
          <div style={grid(170)}>
            <MetricCard label="Users" state="unavailable" />
            <MetricCard label="Roles" state="unavailable" />
            <MetricCard label="Config changes today" state="none" />
          </div>
          <div style={grid(280)}>
            <EntityList title="Users" rows={sampleRows} emptyTitle="No users loaded" emptyText="Search or filter users to see their roles." onOpen={setOpenRow} />
            <EntityList title="Audit trail" rows={sampleRows} emptyTitle="No audit entries" emptyText="Entries appear as changes are made." onOpen={setOpenRow} />
          </div>
          <ActionPanel
            title="Change role"
            scope="One user"
            expectedEffect="Changes what the user can open. Takes effect at next sign-in."
            risk="Privilege change. Needs a second admin to confirm"
            disabledReason="Prototype: role change is not wired."
            result={result}
            onConfirm={() => setResult('refused')}
          />
          {drawer}
        </>
      );

    case 'account':
      return (
        <>
          <div style={grid(170)}>
            <MetricCard label="Plan" state="unavailable" />
            <MetricCard label="Sessions" state="none" />
            <MetricCard label="Two-factor" state="unavailable" />
          </div>
          <div style={grid(280)}>
            <EntityList title="Sessions" rows={sampleRows} emptyTitle="No sessions loaded" emptyText="Your active sessions appear here. You can end any of them." onOpen={setOpenRow} />
            <EntityList title="Invoices" rows={sampleRows} emptyTitle="No invoices" emptyText="Invoices appear once a paid plan is active." onOpen={setOpenRow} />
          </div>
          {drawer}
        </>
      );

    case 'community':
      return (
        <>
          <StatusBanner tone="neutral" title="Community posts are not signals">
            Shared ideas are opinions. They never feed the trading views.
          </StatusBanner>
          <div style={grid(280)}>
            <EntityList title="Posts" rows={sampleRows} emptyTitle="No posts yet" emptyText="Posts you can read appear here." onOpen={setOpenRow} />
            <EntityList title="Following" rows={sampleRows} emptyTitle="Not following anyone" emptyText="Follow traders to see their posts here." />
          </div>
          {drawer}
        </>
      );
  }
};
