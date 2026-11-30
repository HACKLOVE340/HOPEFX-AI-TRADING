/**
 * The caption under the presence character: one short line naming the
 * character in use, and (folded) why the earlier ones in the owner's order were
 * not used. One line, so it never covers the scene or the panels (iPad capture
 * 2026-12-01: the full reasons ran to nine lines over the scene).
 */

import { characterHeadline, characterSkipped, type ResolvedCharacter } from './characterOrder';

export function CharacterCaption({ resolved, note, maxWidth }: { resolved?: ResolvedCharacter; note?: string; maxWidth: number }) {
  const skipped = resolved ? characterSkipped(resolved) : [];
  return (
    <div className="text-dim text-center" style={{ fontSize: 'var(--fs-caption)', maxWidth }} role="status">
      <span>{note ?? (resolved ? characterHeadline(resolved) : '')}</span>
      {skipped.length > 0 && (
        <details style={{ textAlign: 'left' }}>
          <summary style={{ cursor: 'pointer' }}>Why not the others</summary>
          <ul style={{ margin: 0, paddingLeft: 'var(--space-12)' }}>
            {skipped.map((s) => <li key={s}>{s}</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}
