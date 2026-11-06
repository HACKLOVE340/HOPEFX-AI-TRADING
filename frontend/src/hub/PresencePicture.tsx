/**
 * hub/PresencePicture.tsx — the AI Core presence scene, drawn from the approved
 * reference picture (public/hub/ai-core-presence.webp) and brought to life.
 *
 * The picture is the scene: every label, panel, node and figure in it is
 * rendered from the image itself, so nothing in the design is re-drawn or
 * dropped. On top of it sit three layers:
 *
 *  1. Animated light in SVG, in the picture's own pixel space (1536 x 864),
 *     so each path lands on the element it belongs to at any window size.
 *  2. Live state. The presence figure's core, the presence dot, the word
 *     that is active, and the risk level lamp follow `presence`, which is
 *     derived from real inputs in presence.ts. Nothing here decides mood.
 *  3. Transparent hotspots over each panel and base node. Each one is a real
 *     button with a name, and opens the existing workspace it stands for.
 *
 * Unmeasured values stay unmeasured. When risk headroom was never measured the
 * risk lamps stay dark and say so; they do not show a level.
 *
 * Reduced motion stops every animation. The picture and its controls remain.
 */

import { useMemo } from 'react';
import type { Presence, PresenceState } from './presence';
import { FOCUS_RING, HIT_AREA } from './a11yFocus';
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
const RISK_Y = [446, 463, 476, 493];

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

/** Panels, in picture percentages (x/1536, y/864). */
const PANELS: Hotspot[] = [
  { id: 'presence', label: 'Presence: open the AI Assistant', path: '/ai-workspace?tab=assistant', box: [16.0, 14.8, 19.3, 17.8] },
  { id: 'model-route', label: 'Model Route: open AI Core routing', path: '/ai-core', box: [64.2, 13.1, 19.3, 19.2] },
  { id: 'agents', label: 'Agents: open AI Core controls', path: '/ai-core', box: [15.6, 41.2, 18.4, 25.0] },
  { id: 'risk', label: 'Risk: open the Risk Calculator', path: '/risk-calculator', box: [65.3, 42.4, 20.6, 22.6] },
  { id: 'market', label: 'Market: open Research', path: '/research', box: [34.5, 63.2, 30.3, 16.9] },
];

/** Base nodes, centre in picture percentages. */
const NODES: { id: string; label: string; path: string; at: [number, number] }[] = [
  { id: 'simulation', label: 'Simulation', path: '/walk-forward', at: [19.3, 80.7] },
  { id: 'model-governance', label: 'Model Governance', path: '/ai-core', at: [33.4, 84.4] },
  { id: 'transparency', label: 'Transparency', path: '/transparency', at: [51.0, 86.0] },
  { id: 'operations', label: 'Operations', path: '/operations', at: [68.6, 84.4] },
  { id: 'audit', label: 'Audit', path: '/audit', at: [82.7, 80.7] },
];

export interface PresencePictureProps {
  presence: Presence;
  /** The operator's AI budget, measured by the server. Null when not loaded. */
  aiBudget?: { headroomUsd: number; ceilingUsd: number } | null;
  /** Opens a workspace path. The caller owns routing; the picture does not. */
  onOpen: (path: string) => void;
}

export function PresencePicture({ presence, onOpen, aiBudget = null }: PresencePictureProps) {
  const level = useMemo(() => riskLevel(presence.riskHeadroom), [presence.riskHeadroom]);
  const activeWord = WORD_FOR_STATE[presence.state] ?? null;
  const tone = TONE_COLOR[presence.tone];
  const statusLabel = liveStatusLabel(presence.state);
  const intensity = Math.min(1, Math.max(0, presence.intensity));
  // The AI budget line is live only when the server measured a positive ceiling.
  const budgetLine = aiBudget && Number.isFinite(aiBudget.headroomUsd) && Number.isFinite(aiBudget.ceilingUsd) && aiBudget.ceilingUsd > 0
    ? `AI budget: $${aiBudget.headroomUsd.toFixed(2)} left of $${aiBudget.ceilingUsd.toFixed(2)} this month`
    : null;

  return (
    <figure
      className="ppic"
      data-state={presence.state}
      data-tone={presence.tone}
      style={{ ['--ppic-tone' as string]: tone, ['--ppic-i' as string]: String(intensity) }}
      aria-label="AI Core presence"
    >
      <div className="ppic-frame">
        <img className="ppic-img" src={SRC} alt="" draggable={false} />

        {/* 1. animated light, in picture pixel space */}
        <svg className="ppic-svg" viewBox="0 0 1536 864" preserveAspectRatio="none" aria-hidden="true" focusable="false">
          <defs>
            <linearGradient id="ppic-sweep" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0" style={{ stopColor: "var(--scene-glow)" }} stopOpacity="0" />
              <stop offset="0.5" style={{ stopColor: "var(--scene-glow-bright)" }} stopOpacity="0.55" />
              <stop offset="1" style={{ stopColor: "var(--scene-glow)" }} stopOpacity="0" />
            </linearGradient>
          </defs>
          {/* halo ring around the head */}
          <ellipse className="ppic-trace ppic-trace--slow" cx="768" cy="98" rx="104" ry="62" pathLength="100" />
          {/* orbit ring around the figure */}
          <ellipse className="ppic-trace" cx="770" cy="350" rx="455" ry="60" pathLength="100" />
          {/* base platform ring */}
          <ellipse className="ppic-trace ppic-trace--slow" cx="770" cy="688" rx="660" ry="78" pathLength="100" />
          {/* agents orbit */}
          <ellipse className="ppic-trace" cx="345" cy="486" rx="82" ry="34" pathLength="100" transform="rotate(-18 345 486)" />
          {/* model route curve */}
          <path className="ppic-trace ppic-trace--fast" d="M1010 252 C1080 262 1150 212 1232 168" pathLength="100" />
          {/* presence sparkline */}
          <path className="ppic-trace ppic-trace--fast" d="M372 216 L390 204 L404 222 L420 200 L436 214 L452 196 L470 216" pathLength="100" />
          {/* market terrain sheen */}
          <rect className="ppic-sheen" x="590" y="585" width="320" height="70" fill="url(#ppic-sweep)" />
          {/* risk globe ring */}
          <circle className="ppic-globe" cx="1196" cy="428" r="17" />
          {/* presence state dot */}
          <circle className="ppic-state" cx="272" cy="216" r="5" style={{ fill: tone }} />
          {/* active word in the presence list */}
          {activeWord !== null && (
            <rect className="ppic-word" x="488" y={190 + activeWord * 13.2} width="34" height="11" rx="3" />
          )}
          {/* lit risk level */}
          {level !== null && (
            <circle className="ppic-lamp" cx="1252" cy={RISK_Y[level]} r="4.5" />
          )}
        </svg>

        {/* The concept art prints ONLINE and a complete risk scale. These masks
            keep those claims from surviving a live failure or unknown reading. */}
        <div className="ppic-live-status" aria-label={`Presence status: ${statusLabel}`}>
          <span className="ppic-live-status__dot" aria-hidden="true" /> {statusLabel}
        </div>
        <div className="ppic-live-risk" aria-label={level === null ? 'Risk level: not measured' : `Risk level: ${RISK_WORDS[level]}`}>
          {level === null ? 'NOT MEASURED' : RISK_WORDS[level]}
        </div>

        {/* core glow at the chest, pulsing with presence intensity */}
        <div className="ppic-core" aria-hidden="true" />

        {/* presence reason, as a visible caption under the state dot */}
        <p className="ppic-reason">{presence.reason}</p>

        {budgetLine !== null && (
          <p className="ppic-budget">{budgetLine}</p>
        )}

        {level === null && (
          <p className="ppic-unmeasured">Risk headroom not measured</p>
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

        {/* 3. base node hotspots, 44px minimum target */}
        {NODES.map((n) => (
          <button
            key={n.id}
            type="button"
            className={`ppic-hit ppic-hit--node ${HIT_AREA} ${FOCUS_RING}`}
            aria-label={n.label}
            title={n.label}
            style={{ left: `${n.at[0]}%`, top: `${n.at[1]}%` }}
            onClick={() => onOpen(n.path)}
          />
        ))}
      </div>
      <nav className="ppic-mobile-nav" aria-label="AI Core destinations on mobile">
        {[...PANELS, ...NODES].map((destination) => (
          <button
            key={`mobile-${destination.id}`}
            type="button"
            aria-label={`Mobile destination: ${destination.label.split(':')[0]}`}
            onClick={() => onOpen(destination.path)}
          >
            {destination.label.split(':')[0]}
          </button>
        ))}
      </nav>
      <figcaption className="ppic-sr">
        {`Presence: ${presence.state}. ${presence.reason}`}
        {level === null ? ' Risk headroom not measured.' : ` Risk level: ${RISK_WORDS[level]}.`}
      </figcaption>
    </figure>
  );
}

export default PresencePicture;
