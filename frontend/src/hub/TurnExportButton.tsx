/**
 * Superadmin-only download of the recorded presence turns
 * (`hub/turnRecorder.ts`) as a local JSON file, in the shape
 * `ai/evals/turn_timing.py` reads. Nothing is sent to the server: the file is
 * built in the browser and saved through an object URL.
 */
import React, { useCallback, useId, useState } from 'react';
import { Download } from 'lucide-react';
import { useStore, selectUser } from '../store';
import { isSuperAdmin } from '../lib/subscription';
import { exportTurns } from './turnRecorder';
import { FOCUS_RING, HIT_AREA } from './a11yFocus';

function saveLocally(name: string, text: string): void {
  const blob = new Blob([text], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.rel = 'noopener';
  document.body.appendChild(a);
  try {
    a.click();
  } finally {
    a.remove();
    URL.revokeObjectURL(url);
  }
}

export const TurnExportButton: React.FC = () => {
  const user = useStore(selectUser);
  const [, setTick] = useState(0);
  const countId = useId();
  const save = useCallback(() => {
    const turns = exportTurns();
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    saveLocally(
      `presence-turns-${stamp}.json`,
      JSON.stringify({ format: 'hopefx.presence.turns/1', exported_at: new Date().toISOString(), turns }, null, 2),
    );
    setTick((n) => n + 1);
  }, []);
  if (!user || !isSuperAdmin(user.role)) return null;
  const count = exportTurns().length;
  return (
    <div className="flex items-center gap-2 text-dim" style={{ fontSize: 'var(--fs-caption)' }}>
      <button
        type="button"
        onClick={save}
        disabled={count === 0}
        aria-label="Download recorded turns as JSON"
        title={count === 0 ? 'No turns recorded yet' : 'Saved on this device only; nothing is uploaded'}
        aria-describedby={countId}
        className={`${HIT_AREA} ${FOCUS_RING} gap-1 rounded border border-edge px-2 cursor-pointer transition-colors duration-200 hover:bg-surface disabled:cursor-not-allowed disabled:opacity-50`}
      >
        <Download size="1em" aria-hidden="true" />
        Export turns
      </button>
      {/* Not a live region: PresenceCore owns the hub's one polite region, and
          the count changes when turns are recorded, not when this is pressed. */}
      <span id={countId}>{count} turns, saved on this device only</span>
    </div>
  );
};
