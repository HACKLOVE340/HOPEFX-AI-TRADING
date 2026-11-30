/**
 * hub/stage/OwnerPageStage.tsx — the Stage layout: the owner's own presence
 * world page, exactly as the owner built it (owner instruction 2026-12-01).
 *
 * This is a loader, not a scene. It does three things and nothing else:
 *  1. registers `/api/presence/world/sw.js`, scoped to `/api/presence/world/`,
 *     which answers the page's `https://unpkg.com/three@0.186.1/...` imports from
 *     the local copy (the page's bytes are never edited);
 *  2. waits until that worker is ACTIVE — `navigator.serviceWorker.ready` would
 *     never resolve here, because this document is outside the worker's scope;
 *  3. then frames `/api/presence/world/page` (superadmin only; the server checks
 *     the sha256 pin) in a sandboxed same-origin iframe.
 * Owner correction 2026-12-01 (ADR 0066): the page IS the whole presence page.
 * It has its own layouts and controls, so nothing is drawn around it: no
 * switch, no button. If it cannot load — no WebGL, no worker (the page would
 * then fetch three from the network), or a refused route — no frame is drawn,
 * the reason is said, and the old presence components are the fallback. Why this design, and what it does
 * not isolate: docs/ai/presence/STAGING_THE_OWNER_PAGE.md.
 */

import { useEffect, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

import { webglAvailable } from '../themeTokens';

export const OWNER_PAGE_SCOPE = '/api/presence/world/';
export const OWNER_PAGE_WORKER = '/api/presence/world/sw.js';
export const OWNER_PAGE_URL = '/api/presence/world/page';
const ACTIVATION_TIMEOUT_MS = 15_000;

type Phase = { kind: 'starting' } | { kind: 'ready' } | { kind: 'failed'; reason: string };

interface WorkerLike {
  state: string;
  addEventListener: (type: 'statechange', fn: () => void) => void;
  removeEventListener: (type: 'statechange', fn: () => void) => void;
}
interface RegistrationLike { active?: WorkerLike | null; installing?: WorkerLike | null; waiting?: WorkerLike | null }

function untilActive(reg: RegistrationLike): Promise<void> {
  const worker = reg.installing ?? reg.waiting ?? reg.active;
  if (!worker) return Promise.reject(new Error('no worker'));
  if (worker.state === 'activated') return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { worker.removeEventListener('statechange', on); reject(new Error('timeout')); }, ACTIVATION_TIMEOUT_MS);
    function on() {
      if (worker!.state === 'activated') { clearTimeout(timer); worker!.removeEventListener('statechange', on); resolve(); }
      else if (worker!.state === 'redundant') { clearTimeout(timer); worker!.removeEventListener('statechange', on); reject(new Error('redundant')); }
    }
    worker.addEventListener('statechange', on);
  });
}

export function OwnerPageStage({
  fallback,
  webgl,
}: {
  /** The old presence, shown only when the owner page cannot load. */
  fallback: ReactNode;
  /** Test seam: override WebGL detection. */
  webgl?: boolean;
}) {
  const [phase, setPhase] = useState<Phase>({ kind: 'starting' });
  const hasWebgl = webgl ?? webglAvailable();

  useEffect(() => {
    let live = true;
    if (!hasWebgl) {
      setPhase({ kind: 'failed', reason: 'This browser has no WebGL, so the owner presence world cannot be drawn; the presence below is the fallback.' });
      return undefined;
    }
    const sw = typeof navigator !== 'undefined'
      ? (navigator as Navigator & { serviceWorker?: { register: (u: string, o: { scope: string }) => Promise<RegistrationLike> } }).serviceWorker
      : undefined;
    if (!sw || typeof sw.register !== 'function') {
      setPhase({ kind: 'failed', reason: 'This browser has no service workers, so three.js cannot be served locally; the owner page is not loaded from the network.' });
      return undefined;
    }
    sw.register(OWNER_PAGE_WORKER, { scope: OWNER_PAGE_SCOPE })
      .then(untilActive)
      .then(() => { if (live) setPhase({ kind: 'ready' }); })
      .catch(() => {
        if (live) setPhase({ kind: 'failed', reason: 'The local three.js worker could not start (superadmin only), so the owner page is not loaded.' });
      });
    return () => { live = false; };
  }, [hasWebgl]);

  // While the owner page is shown it is the whole page: the app behind it must
  // not keep a scrollbar, or the frame is narrower than the viewport.
  useEffect(() => {
    if (phase.kind === 'failed') return undefined;
    const root = document.documentElement;
    const before = { overflow: root.style.overflow, gutter: root.style.scrollbarGutter };
    root.style.overflow = 'hidden';
    root.style.scrollbarGutter = 'auto'; // index.css reserves a stable gutter on <html>
    return () => { root.style.overflow = before.overflow; root.style.scrollbarGutter = before.gutter; };
  }, [phase.kind]);

  if (phase.kind === 'failed') {
    return (
      <>
        <p role="status" className="text-dim">{phase.reason}</p>
        {fallback}
      </>
    );
  }
  // Portalled to <body>, so no app-shell ancestor can size the fixed box.
  return createPortal(
    <section
      aria-label="Owner presence world"
      style={{ position: 'fixed', inset: 0, zIndex: 'calc(var(--z-support) + 1)' as unknown as number, background: 'var(--bg)' }}
    >
      {phase.kind === 'ready'
        ? (
          <iframe
            title="Owner presence world page"
            src={OWNER_PAGE_URL}
            sandbox="allow-scripts allow-same-origin"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', border: 0 }}
          />
        )
        : <p role="status" className="text-dim" style={{ padding: 'var(--space-12)' }}>Loading the owner presence world…</p>}
    </section>,
    document.body,
  );
}

export default OwnerPageStage;
