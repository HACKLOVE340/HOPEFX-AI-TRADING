/**
 * hub/PresencePicture.tsx — the AI Core presence scene, drawn from the approved
 * reference picture (public/hub/ai-core-presence.webp) and brought to life.
 *
 * The picture is the scene: every label, panel, node and figure in it is
 * rendered from the image itself, so nothing in the design is re-drawn or
 * dropped. The artwork is the owner's 2026-11-06 revision — the five glass
 * pedestal nodes of the previous print are gone, replaced by the
 * "AI HUB · SUMMON ANY WORKSPACE" band, which is now a real control. On top of
 * the picture sit three layers:
 *
 *  1. Animated light in SVG, in the picture's own pixel space (1536 x 864),
 *     so each path lands on the element it belongs to at any window size.
 *  2. Live state. The presence figure's core, the presence dot, the word
 *     that is active, and the risk level lamp follow `presence`, which is
 *     derived from real inputs in presence.ts. Nothing here decides mood.
 *  3. Transparent hotspots over each panel and the summon band. Each one is a
 *     real button with a name, and opens the workspace it stands for.
 *
 * Unmeasured values stay unmeasured. When risk headroom was never measured the
 * risk lamps stay dark and say so; they do not show a level for a number nobody
 * measured.
 *
 * Reduced motion stops every animation. The picture and its controls remain.
 */

import { useEffect, useMemo, useRef } from 'react';
import type { Presence, PresenceChannels, PresenceState } from './presence';
import { usePresenceLife } from './usePresenceLife';
import { usePresenceDemo } from './presenceDemo';
import { FOCUS_RING, HIT_AREA } from './a11yFocus';
import { MOBILE_NAV_LANE, releaseLane, reserveLane } from './floatingLanes';
import './PresencePicture.css';

const SRC = '/hub/ai-core-presence.webp';

/** Which of the picture's four words is active, from the presence state. */
const WORD_FOR_STATE: Partial<Record<PresenceState, number>> = {
  listening: 0,
  thinking: 1,
  speaking: 2,
  explaining: 3,
};

/** Risk lamp levels, from measured headroom. Null headroom lights nothing. */
function riskLevel(headroom: number | null): number | null {
  if (headroom === null || !Number.isFinite(headroom)) return null;
  if (headroom >= 0.5) return 0; // LOW
  if (headroom >= 0.25) return 1; // MEDIUM
  if (headroom >= 0.1) return 2; // HIGH
  return 3; // CRITICAL
}
const RISK_WORDS = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;
/** Lamp rows, measured on the 2026-11-06 print (px in 1536 x 864). */
const RISK_Y = [448, 462, 476, 490];

function liveStatusLabel(state: PresenceState): string {
  switch (state) {
    case 'idle': return 'ONLINE';
    case 'offline': return 'OFFLINE';
    case 'degraded': return 'DEGRADED';
    case 'alerting': return 'ALERT';
    case 'listening': return 'LISTENING';
    case 'thinking': return 'THINKING';
    case 'speaking': return 'SPEAKING';
    case 'explaining': return 'EXPLAINING';
    default: return 'UNKNOWN';
  }
}

/** Theme tokens (index.css), so the picture follows the theme and branding. */
const TONE_COLOR: Record<Presence['tone'], string> = {
  ok: 'var(--ok)',
  info: 'var(--info)',
  warn: 'var(--warn)',
  bad: 'var(--failed)',
  dead: 'var(--text-faint)',
};

interface Hotspot {
  id: string;
  label: string;
  path: string;
  /** Box in picture percentages: left, top, width, height. */
  box: [number, number, number, number];
}

/**
 * Panels, in picture percentages — measured on the 2026-11-06 print with a
 * 5% grid overlay and pixel scans (full 2560x1440, scaled to the 1536 space).
 */
const PANELS: Hotspot[] = [
  { id: 'presence', label: 'Presence: open the AI Assistant', path: '/ai-workspace?tab=assistant', box: [13.4, 16.0, 23.8, 23.2] },
  { id: 'model-route', label: 'Model Route: open AI Core routing', path: '/ai-core?tab=Model%20chain', box: [61.0, 11.0, 25.6, 24.4] },
  { id: 'agents', label: 'Agents: open AI Core controls', path: '/ai-core?tab=Overview', box: [13.4, 40.4, 24.0, 21.0] },
  { id: 'risk', label: 'Risk: open the Risk Calculator', path: '/risk-calculator', box: [62.4, 40.4, 27.2, 24.8] },
  { id: 'market', label: 'Market: open Research', path: '/research', box: [32.4, 62.2, 35.2, 19.2] },
];

/**
 * The 2026-11-06 print retired the five glass pedestal nodes the previous
 * version carried (Simulation, Model Governance, Transparency, Operations,
 * Audit). Their hotspots are retired with them: a button over an element that
 * is no longer in the picture is a dead control wearing artwork. The bottom
 * band now reads "AI HUB · SUMMON ANY WORKSPACE" — rendered below as one real
 * summon control, which is the invitation the print makes.
 */

export interface PresencePictureProps {
  presence: Presence;
  /**
   * Per-channel evidence levels (ADR 0049) — how alive each panel's filament
   * flows. Derived by the caller from the same inputs the presence derives
   * from; when absent the engine falls back to the minimum honest set the
   * presence itself implies.
   */
  channels?: PresenceChannels;
  /** The operator's AI budget, measured by the server. Null when not loaded. */
  aiBudget?: { headroomUsd: number; ceilingUsd: number } | null;
  /** Opens a workspace path. The caller owns routing; the picture does not. */
  onOpen: (path: string) => void;
  /**
   * Summons the workspace input — the promise the print's own bottom band
   * makes. Optional only because standalone callers may have nothing to
   * summon into; when absent the band renders as static art, never as a
   * button that does nothing.
   */
  onSummon?: () => void;
}

export function PresencePicture({ presence, channels, onOpen, aiBudget = null, onSummon }: PresencePictureProps) {
  // The labelled demo harness (?presenceDemo=1): when active it seeds the
  // picture with bounded demo evidence, badged on the picture's face;
  // otherwise every value below is the real measured one (hub/presenceDemo.ts).
  const demo = usePresenceDemo();
  const shown = demo ? demo.presence : presence;
  const shownChannels = demo ? demo.channels : channels;
  const level = useMemo(() => riskLevel(shown.riskHeadroom), [shown.riskHeadroom]);
  const life = usePresenceLife(shown, shownChannels, demo ? demo.speaking : shown.state === 'speaking');
  const activeWord = WORD_FOR_STATE[shown.state] ?? null;
  const tone = TONE_COLOR[shown.tone];
  const statusLabel = liveStatusLabel(shown.state);
  const intensity = Math.min(1, Math.max(0, shown.intensity));
  // The AI budget line is live only when the server measured a positive ceiling.
  const budgetLine = aiBudget && Number.isFinite(aiBudget.headroomUsd) && Number.isFinite(aiBudget.ceilingUsd) && aiBudget.ceilingUsd > 0
    ? `AI budget: $${aiBudget.headroomUsd.toFixed(2)} left of $${aiBudget.ceilingUsd.toFixed(2)} this month`
    : null;

  // The mobile nav is the phone operator's primary navigation, and it sits
  // directly above the strip the bottom-edge floaters climb to: measured at
  // 390x844 with the dock open, the pill, the launcher and the ⌘K hint each
  // parked partially on top of its buttons — nobody knew it was there. It
  // claims its measured box while it renders; `display: none` on desktop
  // measures 0x0 and publishes nothing, so the same effect covers the
  // breakpoint and a fold or rotation re-decides the stack on resize.
  const navRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const publish = () => {
      const el = navRef.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        reserveLane(MOBILE_NAV_LANE, { x: r.x, y: r.y, width: r.width, height: r.height });
      } else {
        releaseLane(MOBILE_NAV_LANE);
      }
    };
    publish();
    window.addEventListener('resize', publish);
    return () => {
      window.removeEventListener('resize', publish);
      releaseLane(MOBILE_NAV_LANE);
    };
  }, []);

  return (
    <figure
      className="ppic"
      data-state={shown.state}
      data-tone={shown.tone}
      data-demo={demo ? 'demo' : undefined}
      data-life={life.active ? 'on' : 'still'}
      style={{ ['--ppic-tone' as string]: tone, ['--ppic-i' as string]: String(intensity) }}
      aria-label="AI Core presence"
    >
      <div className="ppic-frame" ref={life.frameRef}>
        <img className="ppic-img" src={SRC} alt="" draggable={false} ref={life.artRef} />

        {/* 0. the life layer — evidence-driven light over the artwork (ADR 0049).
            Presentation only: aria-hidden, unclickable, empty under reduced
            motion, and it draws nothing for a dead presence. */}
        <canvas ref={life.canvasRef} className="ppic-life" aria-hidden="true" />

        {/* 1. animated light, in picture pixel space */}
        <svg className="ppic-svg" viewBox="0 0 1536 864" preserveAspectRatio="none" aria-hidden="true" focusable="false">
          <defs>
            <linearGradient id="ppic-sweep" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0" style={{ stopColor: "var(--scene-glow)" }} stopOpacity="0" />
              <stop offset="0.5" style={{ stopColor: "var(--scene-glow-bright)" }} stopOpacity="0.55" />
              <stop offset="1" style={{ stopColor: "var(--scene-glow)" }} stopOpacity="0" />
            </linearGradient>
          </defs>
          {/* halo ring around the head (head centre ~y80 on the new print) */}
          <ellipse className="ppic-trace ppic-trace--slow" cx="768" cy="80" rx="100" ry="58" pathLength="100" />
          {/* orbit ring around the figure */}
          <ellipse className="ppic-trace" cx="768" cy="356" rx="430" ry="50" pathLength="100" />
          {/* base platform ring */}
          <ellipse className="ppic-trace ppic-trace--slow" cx="770" cy="700" rx="640" ry="66" pathLength="100" />
          {/* agents orbit */}
          <ellipse className="ppic-trace" cx="345" cy="486" rx="82" ry="34" pathLength="100" transform="rotate(-18 345 486)" />
          {/* model route curve */}
          <path className="ppic-trace ppic-trace--fast" d="M1010 252 C1080 262 1150 212 1232 168" pathLength="100" />
          {/* presence sparkline (measured x 403-494, y 198-239) */}
          <path className="ppic-trace ppic-trace--fast" d="M403 224 L418 210 L430 230 L444 202 L458 222 L472 198 L486 216 L494 208" pathLength="100" />
          {/* market terrain sheen */}
          <rect className="ppic-sheen" x="570" y="575" width="360" height="85" fill="url(#ppic-sweep)" />
          {/* risk globe ring (the on-globe target sits at ~1201,419) */}
          <circle className="ppic-globe" cx="1201" cy="419" r="17" />
          {/* presence state dot (the printed ONLINE dot sits at 271,213) */}
          <circle className="ppic-state" cx="271" cy="213" r="5" style={{ fill: tone }} />
          {/* active word in the presence list (rows ~12.7px apart from y187) */}
          {activeWord !== null && (
            <rect className="ppic-word" x="476" y={187 + activeWord * 12.7} width="44" height="9" rx="3" />
          )}
          {/* lit risk level (the printed LOW dot column, x~1256) */}
          {level !== null && (
            <circle className="ppic-lamp" cx="1256" cy={RISK_Y[level]} r="4.5" />
          )}
        </svg>

        {/* The concept art prints ONLINE and a complete risk scale. These masks
            keep those claims from surviving a live failure or unknown reading. */}
        {demo && (
          <span className="ppic-demo-chip" role="status">demo evidence — not live</span>
        )}
        <div className="ppic-live-status" aria-label={`Presence status: ${statusLabel}`}>
          <span className="ppic-live-status__dot" aria-hidden="true" /> {statusLabel}
        </div>
        <div className="ppic-live-risk" aria-label={level === null ? 'Risk level: not measured' : `Risk level: ${RISK_WORDS[level]}`}>
          {level === null ? 'NOT MEASURED' : RISK_WORDS[level]}
        </div>

        {/* core glow at the chest, pulsing with presence intensity */}
        <div className="ppic-core" aria-hidden="true" />

        {/* The presence panel's captions — one stack inside the painted
            panel, so the words never spill across a neighbouring panel's
            glass (the 2026-11-06 screenshot showed the reason crossing into
            the agents slab and turning to mud). The full reason stays in the
            title for hover and is unchanged for screen readers; the visual
            clamp is presentation only. */}
        <div className="ppic-captions">
          <p className="ppic-reason" title={shown.reason}>{shown.reason}</p>
          {budgetLine !== null && (
            <p className="ppic-budget">{budgetLine}</p>
          )}
        </div>

        {level === null && (
          <p className="ppic-unmeasured" title="Risk headroom not measured">Risk headroom not measured</p>
        )}

        {/* 3. panel hotspots */}
        {PANELS.map((p) => (
          <button
            key={p.id}
            type="button"
            className={`ppic-hit ppic-hit--panel ${HIT_AREA} ${FOCUS_RING}`}
            aria-label={p.label}
            title={p.label}
            style={{ left: `${p.box[0]}%`, top: `${p.box[1]}%`, width: `${p.box[2]}%`, height: `${p.box[3]}%` }}
            onClick={() => onOpen(p.path)}
          />
        ))}

        {/* the print's own invitation, made real: the bottom band summons the
            workspace input. Static art when the caller has nothing to summon
            into — never a button that does nothing. */}
        {onSummon && (
          <button
            type="button"
            className={`ppic-summon ${HIT_AREA} ${FOCUS_RING}`}
            aria-label="AI Hub: summon any workspace"
            title="Summon any workspace"
            onClick={onSummon}
          />
        )}
      </div>
      <nav ref={navRef} className="ppic-mobile-nav" aria-label="AI Core destinations on mobile">
        {PANELS.map((destination) => (
          <button
            key={`mobile-${destination.id}`}
            type="button"
            aria-label={`Mobile destination: ${destination.label.split(':')[0]}`}
            onClick={() => onOpen(destination.path)}
          >
            {destination.label.split(':')[0]}
          </button>
        ))}
        {onSummon && (
          <button
            type="button"
            aria-label="Mobile destination: Summon any workspace"
            onClick={onSummon}
          >
            Summon
          </button>
        )}
      </nav>
      <figcaption className="ppic-sr">
        {`Presence: ${presence.state}. ${presence.reason}`}
        {level === null ? ' Risk headroom not measured.' : ` Risk level: ${RISK_WORDS[level]}.`}
      </figcaption>
    </figure>
  );
}

export default PresencePicture;
