/**
 * Which build is on screen.
 *
 * There was no way to tell, and that cost real time: a reader saying "the page is
 * unchanged" and an author saying "the page is deployed" can both be right — the browser
 * may be holding an earlier bundle, or the preview may be pointed at a recycled sandbox.
 * With no stamp on the screen, nobody can settle it and the conversation goes in circles.
 *
 * So every build bakes in the commit it came from and the minute it was built
 * (`__BUILD_COMMIT__` / `__BUILD_TIME__`, injected by `vite.config.ts`). The sidebar shows
 * them at the bottom where an operator would look for a version string.
 *
 * The stamp also compares itself against the running **server**: `/api/health` reports the
 * backend's own version. A frontend and a backend from different builds is normally
 * harmless (they are independently deployable) and occasionally the whole explanation for
 * a surface that "did not change", so the stamp states it rather than hiding it.
 */
import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';

const built = typeof __BUILD_TIME__ === 'string' ? __BUILD_TIME__ : '';
const commit = typeof __BUILD_COMMIT__ === 'string' ? __BUILD_COMMIT__ : 'unknown';

/** Minutes/hours/days since the build, coarse enough to stay readable. */
function age(iso: string): string {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return '';
  const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

export const BuildStamp: React.FC<{ compact?: boolean }> = ({ compact }) => {
  const [server, setServer] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    // Health, not version: it is the only endpoint guaranteed to exist and to be public.
    fetch('/api/health', { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!alive || !d) return;
        const v = d.version ?? d.app_version ?? d.build ?? null;
        setServer(typeof v === 'string' ? v : null);
      })
      .catch(() => { /* a stamp that cannot be read is absent, not zero */ });
    return () => { alive = false; };
  }, []);

  const label = built ? `${commit} · ${age(built)}` : commit;
  const title = [
    `Frontend build: ${commit}`,
    built ? `built ${built}` : 'build time not recorded',
    server ? `server version: ${server}` : 'server version not reported',
    'If this stamp does not change after a rebuild, the browser is holding an earlier bundle — hard-reload it.',
  ].join('\n');

  return (
    <span
      data-testid="build-stamp"
      title={title}
      style={{
        alignItems: 'center',
        color: 'var(--text-faint)',
        display: 'inline-flex',
        fontFamily: 'var(--font-mono)',
        fontSize: 'var(--fs-micro)',
        gap: 4,
        letterSpacing: 0,
      }}
    >
      <RefreshCw size={10} strokeWidth={2} aria-hidden />
      {compact ? commit : `build ${label}`}
    </span>
  );
};

export default BuildStamp;
