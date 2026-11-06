/**
 * Dev-only prototype of the role workspaces and shared primitives.
 *
 * Mounted at /workspace-prototype only when import.meta.env.DEV is true.
 * It is not linked from navigation and does not fetch data. Every value is a
 * layout placeholder. The mode toggle previews how a state looks. It does not
 * change the server's trading mode.
 */

import React, { useState } from 'react';
import { WORKSPACES, WorkspaceBody, WorkspaceShell, type WorkspaceId } from '../components/workspace/WorkspaceShell';
import { StatusBanner } from '../components/workspace/primitives';
import { PageShell } from '../components/system/PageShell';

const WorkspacePrototype: React.FC = () => {
  const [active, setActive] = useState<WorkspaceId>('trader');
  const [mode, setMode] = useState<'paper' | 'live' | 'unknown'>('paper');
  const def = WORKSPACES.find((w) => w.id === active) ?? WORKSPACES.find((w) => w.id === 'trader');
  if (!def) return null;

  return (
    <PageShell title="Workspace prototype" width="wide">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
      <StatusBanner tone="info" title="Prototype. Development only. Not linked from navigation">
        Layout skeletons with no real figures. The mode toggle previews a state. It does not change the server.
      </StatusBanner>

      <nav aria-label="Workspaces" style={{ display: 'flex', gap: 'var(--space-6)', flexWrap: 'wrap' }}>
        {WORKSPACES.map((w) => (
          <button
            key={w.id}
            type="button"
            aria-pressed={w.id === active}
            onClick={() => setActive(w.id)}
            style={{
              minHeight: 40, padding: '0 14px', borderRadius: 999, cursor: 'pointer', font: 'inherit', fontWeight: 600,
              border: `1px solid ${w.id === active ? 'var(--accent-edge)' : 'var(--border)'}`,
              background: w.id === active ? 'var(--accent-soft)' : 'var(--surface)',
              color: w.id === active ? 'var(--link)' : 'var(--text)',
            }}
          >
            {w.name}
          </button>
        ))}
      </nav>

      <fieldset style={{ border: 0, padding: 0, margin: 0, display: 'flex', gap: 'var(--space-6)', alignItems: 'center', flexWrap: 'wrap' }}>
        <legend style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginRight: 'var(--space-8)' }}>Preview mode state</legend>
        {(['paper', 'live', 'unknown'] as const).map((m) => (
          <label key={m} style={{ minHeight: 36, display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', padding: '0 10px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)', cursor: 'pointer' }}>
            <input type="radio" name="preview-mode" aria-label={`Preview ${m}`} checked={mode === m} onChange={() => setMode(m)} />
            {m}
          </label>
        ))}
      </fieldset>

      <WorkspaceShell def={def} mode={mode}>
        <WorkspaceBody id={def.id} />
      </WorkspaceShell>
      </div>
    </PageShell>
  );
};

export default WorkspacePrototype;
