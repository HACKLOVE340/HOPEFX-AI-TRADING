/**
 * hub/presence/CommandCenter.tsx — the composition from the approved brief.
 *
 * Figure at the centre of a dark chamber, ringed by floating glass panels. The
 * panels are whatever the workspace engine handed over: this file decides how
 * they *look* and where a field of that size sits, never which ones exist. That
 * split is §23 of the brief (layout engine independent of content engine) and
 * it is why the ambient five live in `panelField.ts` as a fallback rather than
 * as a layout.
 *
 * The figure is `PresenceCore`, the same renderer the rest of the hub uses, so
 * the avatar cannot drift from what the voice and the state machine do. What is
 * new here is the room around it.
 */

import { useEffect, useRef, useState } from 'react';

import { PresenceCore } from '../PresenceCore';
import type { Presence } from '../presence';
import type { Surface } from '../workspace';
import {
  ambientPanels,
  descriptorsFromSurfaces,
  needsAttention,
  slotsFor,
  sourcesFromPlane,
  valuesFromPlane,
  type AmbientSources,
  type PanelDescriptor,
  type PlaneFacts,
} from './panelField';

export interface CommandCenterProps {
  presence: Presence;
  /** What the AI opened, in the engine's own terms. Empty means "ambient". */
  surfaces?: readonly Surface[];
  /**
   * What the plane measured. Preferred over `sources`: it is the smaller,
   * harder-to-fake surface, and `sourcesFromPlane` turns it into statuses in
   * one place rather than at each call site.
   */
  facts?: PlaneFacts;
  sources?: AmbientSources;
  reducedMotion?: boolean;
  /** True when this role may not read the surfaces; every panel says so. */
  locked?: boolean;
  utterance?: string;
  speechProgress?: number | null;
  speaking?: boolean;
  onSummon?: () => void;
  /**
   * The projection's scale, from the same `Projection` the stage already
   * switches on. `minimise` is a real command with a real effect — a figure
   * that ignores it would make the spoken command a no-op on the one
   * composition where the figure is the whole screen.
   */
  figureScale?: number;
}

export function CommandCenter({
  presence,
  surfaces = [],
  facts,
  sources,
  reducedMotion,
  locked = false,
  utterance = '',
  speechProgress = null,
  speaking = false,
  onSummon,
  figureScale = 1,
}: CommandCenterProps) {
  const resolved = sources ?? sourcesFromPlane(facts);
  const values = valuesFromPlane(facts);
  const panels: PanelDescriptor[] =
    surfaces.length > 0
      ? descriptorsFromSurfaces(surfaces, resolved, locked)
      : ambientPanels(resolved, locked, values);

  // The engine can hand over more than the field can hold. Refusing to render
  // would blank the plane; dropping silently would hide intent. So we keep the
  // ones the engine ranked first and say that we trimmed.
  const overflow = Math.max(0, panels.length - 6);
  const shown = overflow > 0 ? panels.slice(0, 6) : panels;
  const slots = slotsFor(shown.length);

  const stageRef = useRef<HTMLDivElement>(null);
  const size = useMeasuredFigure(stageRef, figureScale);
  const prefersReduced = usePrefersReducedMotion();
  const tuned = reducedMotion ?? prefersReduced;

  const alarming = shown.filter((p) => needsAttention(p.state)).map((p) => p.title);

  return (
    <div
      ref={stageRef}
      style={{
        position: 'relative',
        display: 'grid',
        gridTemplateColumns: 'repeat(12, minmax(0, 1fr))',
        gridTemplateRows: 'repeat(9, minmax(0, 1fr))',
        gap: 'clamp(8px, 1.1vh, 16px)',
        width: '100%',
        height: '100%',
        minHeight: 320,
        padding: 'clamp(10px, 1.6vw, 26px)',
        isolation: 'isolate',
        overflow: 'hidden',
        borderRadius: 'var(--r-xl)',
        background:
          'radial-gradient(120% 90% at 50% 38%, var(--plane-chamber-edge) 0%, var(--plane-chamber-mid) 58%, var(--plane-chamber) 100%)',
        color: 'var(--plane-ink)',
      }}
    >
      {/* Concentric floor rings. Decor, so it is hidden from the tree. */}
      <div aria-hidden style={{ position: 'absolute', inset: 0, zIndex: 0, pointerEvents: 'none' }}>
        {[0.32, 0.46, 0.62, 0.8].map((r, i) => (
          <span
            key={r}
            style={{
              position: 'absolute',
              left: '50%',
              top: '62%',
              width: `${r * 100}%`,
              aspectRatio: '1 / 1',
              transform: 'translate(-50%, -50%)',
              borderRadius: '50%',
              border: `1px solid rgba(86,150,255,${0.16 - i * 0.03})`,
              boxShadow: i === 0 ? '0 0 90px rgba(64,132,255,0.18) inset' : undefined,
            }}
          />
        ))}
      </div>

      <div
        style={{
          gridColumn: '1 / -1',
          gridRow: '1 / -1',
          position: 'relative',
          zIndex: 1,
          // The slots are grid lines, so this layer must itself be the grid:
          // without it every panel stacked full-width over the figure
          // (measured in Chromium 2026-11-09).
          display: 'grid',
          gridTemplateColumns: 'repeat(12, minmax(0, 1fr))',
          gridTemplateRows: 'repeat(9, minmax(0, 1fr))',
          gap: 'inherit',
          minHeight: 0,
          // The wordmark's own band (iPad 1390x2000, 2026-12-01: the PRESENCE
          // card started at the top edge and "HOPEFX AI HUB" was drawn over it).
          paddingTop: '44px',
        }}
        data-panel-grid
      >
        {shown.map((panel, i) => (
          <Panel
            key={panel.id}
            panel={panel}
            slot={slots[i]!}
            index={i}
            reducedMotion={tuned}
          />
        ))}

        <div
          style={{
            gridColumn: '5 / span 4',
            gridRow: '1 / span 5',
            display: 'grid',
            placeItems: 'center',
            position: 'relative',
          }}
        >
          <PresenceCore
            presence={presence}
            size={size}
            reducedMotion={tuned}
            utterance={utterance}
            speechProgress={speechProgress}
            speaking={speaking}
            announce={attentionSentence(alarming, overflow)}
          />
        </div>
      </div>

      <Chrome onSummon={onSummon} reducedMotion={tuned} />
    </div>
  );
}

/**
 * Panels are placed with grid lines, which means the layout is CSS — no
 * absolute maths to drift at a viewport edge, and no re-layout when the count
 * changes: the slots simply refer to different cells.
 */
function Panel({
  panel,
  slot,
  index,
  reducedMotion,
}: {
  panel: PanelDescriptor;
  slot: { column: string; row: string };
  index: number;
  reducedMotion: boolean;
}) {
  const dim = panel.state === 'locked' || panel.state === 'refused';
  return (
    <article
      aria-label={`${panel.title} panel`}
      style={{
        gridColumn: slot.column,
        gridRow: slot.row,
        position: 'relative',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
        minHeight: 0,
        padding: '10px 12px',
        borderRadius: 'var(--r-lg)',
        border: `1px solid ${dim ? 'rgba(255,138,128,0.28)' : 'rgba(150,190,255,0.18)'}`,
        background: 'linear-gradient(160deg, rgba(19,27,46,0.86), rgba(9,13,24,0.9))',
        boxShadow: '0 18px 40px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.05)',
        backdropFilter: 'blur(14px)',
        transform: reducedMotion ? undefined : `translateY(${(index % 2 === 0 ? -1 : 1) * 1}px)`,
        opacity: panel.state === 'locked' ? 0.72 : 1,
        overflow: 'hidden',
      }}
    >
      <header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <h3
          style={{
            margin: 0,
            fontSize: 'var(--fs-plane-label)',
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            fontWeight: 600,
            color: 'var(--plane-ink-strong)',
          }}
        >
          {panel.title}
        </h3>
        <StatePip state={panel.state} />
      </header>

      {panel.value !== undefined && (
        <p style={{ margin: 0, fontSize: 'var(--fs-plane-figure)', lineHeight: 1.1, fontWeight: 600 }}>{panel.value}</p>
      )}
      {panel.meta && <p style={{ margin: 0, fontSize: 'var(--fs-plane-label)', color: 'var(--plane-ink-faint)' }}>{panel.meta}</p>}

      {panel.reason && (
        <p
          role={needsAttention(panel.state) ? 'alert' : undefined}
          style={{
            margin: 0,
            fontSize: 'var(--fs-micro)',
            lineHeight: 1.4,
            color: needsAttention(panel.state) ? 'var(--failed)' : 'var(--plane-ink-dim)',
          }}
        >
          {panel.reason}
        </p>
      )}

      <Viz kind={panel.viz ?? 'none'} />
    </article>
  );
}

function StatePip({ state }: { state: PanelDescriptor['state'] }) {
  const colour =
    state === 'nominal'
      ? 'var(--ok)'
      : state === 'loading'
        ? 'rgba(160,190,240,0.6)'
        : state === 'stale'
          ? 'var(--degraded)'
          : 'var(--failed)';
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
      <span
        aria-hidden
        style={{
          width: 5,
          height: 5,
          borderRadius: '50%',
          background: colour,
          boxShadow: `0 0 8px ${colour}`,
        }}
      />
      <span style={{ fontSize: 'var(--fs-plane-micro)', letterSpacing: '0.12em', textTransform: 'uppercase', color: colour }}>
        {state}
      </span>
    </span>
  );
}

/** Miniature bodies. Static SVG: no measurement, so nothing to lie about. */
function Viz({ kind }: { kind: NonNullable<PanelDescriptor['viz']> }) {
  if (kind === 'none') return <div style={{ flex: 1 }} />;
  const common = { width: '100%', height: 34, display: 'block', marginTop: 'auto' } as const;
  if (kind === 'line' || kind === 'mountain' || kind === 'wave') {
    const d =
      kind === 'wave'
        ? 'M0 17 Q 10 4 20 17 T 40 17 T 60 17 T 80 17 T 100 17'
        : kind === 'mountain'
          ? 'M0 30 L 14 18 L 24 24 L 38 8 L 50 20 L 64 12 L 78 22 L 100 6'
          : 'M0 26 L 12 22 L 24 24 L 36 15 L 50 18 L 62 11 L 76 14 L 100 5';
    return (
      <svg aria-hidden viewBox="0 0 100 34" preserveAspectRatio="none" style={common}>
        <path d={`${d} L 100 34 L 0 34 Z`} fill="rgba(86,150,255,0.14)" />
        <path d={d} fill="none" stroke="rgba(130,190,255,0.85)" strokeWidth="1.1" />
      </svg>
    );
  }
  if (kind === 'orb') {
    return (
      <svg aria-hidden viewBox="0 0 40 34" style={common}>
        <defs>
          <radialGradient id="cc-orb" cx="38%" cy="34%">
            <stop offset="0%" stopColor="var(--hologram-core)" />
            <stop offset="46%" stopColor="var(--hologram-mid)" />
            <stop offset="100%" stopColor="var(--hologram-deep)" />
          </radialGradient>
        </defs>
        <circle cx="20" cy="17" r="12" fill="url(#cc-orb)" opacity="0.9" />
        <circle cx="20" cy="17" r="15.5" fill="none" stroke="rgba(120,170,255,0.4)" />
      </svg>
    );
  }
  // agents: orbits
  return (
    <svg aria-hidden viewBox="0 0 60 34" style={common}>
      <ellipse cx="30" cy="17" rx="20" ry="7" fill="none" stroke="rgba(120,170,255,0.35)" />
      <ellipse cx="30" cy="17" rx="9" ry="14" fill="none" stroke="rgba(120,170,255,0.22)" />
      {[
        [50, 17],
        [21, 10],
        [30, 31],
        [30, 3],
      ].map(([x, y]) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r="2" fill="var(--hologram-particle)" />
      ))}
    </svg>
  );
}

/**
 * What the operator should hear about the panels. Read through PresenceCore's
 * polite region (the hub's only one), not a region of this component's own.
 */
function attentionSentence(alarming: string[], overflow: number): string {
  const head =
    alarming.length > 0
      ? `${alarming.length} of ${alarming.length} panels need attention: ${alarming.join(', ')}.`
      : 'All panels nominal.';
  return head + (overflow > 0 ? ` ${overflow} further surface${overflow === 1 ? '' : 's'} hidden.` : '');
}

function Chrome({
  onSummon,
  reducedMotion,
}: {
  onSummon?: () => void;
  reducedMotion: boolean;
}) {
  const corner: React.CSSProperties = {
    position: 'absolute',
    fontSize: 'var(--fs-plane-micro)',
    letterSpacing: '0.16em',
    textTransform: 'uppercase',
    color: 'rgba(150,175,215,0.42)',
    zIndex: 3,
    pointerEvents: 'none',
  };
  return (
    <>
      <div
        data-wordmark
        style={{
          position: 'absolute',
          top: 12,
          left: 14,
          zIndex: 3,
          display: 'flex',
          alignItems: 'center',
          gap: 8,
        }}
      >
        <svg aria-hidden viewBox="0 0 24 24" width={16} height={16}>
          <circle cx="12" cy="12" r="10.5" fill="none" stroke="rgba(150,190,255,0.55)" />
          <circle cx="12" cy="12" r="4" fill="rgba(120,170,255,0.85)" />
          <path d="M12 1.5v5M12 17.5v5M1.5 12h5M17.5 12h5" stroke="rgba(150,190,255,0.4)" />
        </svg>
        <span style={{ fontSize: 'var(--fs-label)', letterSpacing: '0.22em', fontWeight: 600 }}>HOPEFX</span>
        <span style={{ fontSize: 'var(--fs-plane-micro)', letterSpacing: '0.18em', color: 'rgba(150,175,215,0.5)' }}>AI HUB</span>
      </div>

      {/* Only a label nothing has to measure. "secure channel" and "paper
          execution" used to sit in these corners as if they were state; no
          source backs either, so they are gone (2026-11-09). */}
      <span style={{ ...corner, top: '48%', left: 8, writingMode: 'vertical-rl' }}>operator view</span>

      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 10,
          zIndex: 3,
          display: 'grid',
          justifyItems: 'center',
          gap: 4,
        }}
      >
        <span style={{ fontSize: 'var(--fs-plane-micro)', letterSpacing: '0.3em', color: 'rgba(170,195,235,0.55)' }}>AI HUB</span>
        <button
          type="button"
          onClick={onSummon}
          disabled={!onSummon}
          style={{
            appearance: 'none',
            border: '1px solid rgba(150,190,255,0.3)',
            borderRadius: 999,
            background: 'rgba(20,32,60,0.7)',
            color: 'var(--plane-ink)',
            padding: '5px 16px',
            fontSize: 'var(--fs-plane-micro)',
            letterSpacing: '0.18em',
            cursor: onSummon ? 'pointer' : 'default',
            transition: reducedMotion ? undefined : 'background 160ms ease, border-color 160ms ease',
          }}
        >
          SUMMON INTO WORKSPACE
        </button>
      </div>

    </>
  );
}


function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const on = () => setReduced(mq.matches);
    mq.addEventListener?.('change', on);
    return () => mq.removeEventListener?.('change', on);
  }, []);
  return reduced;
}

/**
 * The figure is sized from the stage, not from a constant: the same composition
 * has to hold at 360 wide and at 1920, and `PresenceCore` takes pixels.
 */
function useMeasuredFigure(ref: React.RefObject<HTMLDivElement | null>, scale: number): number {
  const [base, setBase] = useState(260);
  useEffect(() => {
    const node = ref.current;
    if (!node || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(([entry]) => {
      const width = entry?.contentRect.width ?? 0;
      const height = entry?.contentRect.height ?? 0;
      const ideal = Math.min(width * 0.26, height * 0.52);
      setBase(Math.round(Math.max(160, Math.min(360, ideal))));
    });
    ro.observe(node);
    return () => ro.disconnect();
  }, [ref]);
  // Scale is applied after the clamp so that `minimise` always changes the
  // rendered size even when the stage is too small for the 160px floor to be
  // reached any other way.
  const safeScale = Number.isFinite(scale) && scale > 0 ? scale : 1;
  return Math.max(72, Math.round(base * safeScale));
}
