/**
 * hub/VizMarks.tsx — §21's renderers: intensity, relationships, chronology, media.
 *
 * ## Every one of these has a table-view twin
 *
 * A heatmap encodes magnitude in colour and a graph encodes category in colour.
 * Colour alone is not a channel everybody has, and a tooltip is not a substitute
 * because it gates the value behind a gesture. So each mark component is paired
 * with a table the same data renders into, and the panel carries a switch.
 * That is the accessible twin, not a debug view.
 *
 * ## Hover and keyboard show the same thing
 *
 * Every cell, node and event is a focusable target with a description. A reader
 * on a keyboard gets what a reader with a mouse gets — and the description is
 * the same string, from one place, so the two cannot drift apart.
 *
 * ## Colours come from `vizPalette.ts` and nowhere else
 *
 * They were validated against this workspace's real surface. A literal hex in
 * this file would be a colour nobody measured.
 */

import React, { useEffect, useRef, useState } from 'react';

import { Pause, Play, Volume2, VolumeX } from 'lucide-react';

import { CATEGORY, GRID, INK, OTHER, categoryColour, intensityStep } from './vizPalette';
import { usePrefersReducedMotion } from './usePrefersReducedMotion';
import type { AffordanceVisibility } from './a11yPointer';
import type { Cell, Edge, Event, Node } from './surfaceData';
import {
  DEFAULT_CAMERA,
  describeSurface,
  expectedFaceCount,
  meshFaces,
  warrants3D,
  type SurfaceGrid,
} from './surface3d';

const cellLabel = (c: Cell) => `${c.column}, ${c.row}: ${c.label}`;

/**
 * Shared style for a focusable mark.
 *
 * The outline is deliberately NOT removed. The first version set
 * `outline: 'none'` and leaned on a JavaScript-driven ring drawn from the same
 * state as hover — which looks equivalent and is not: it disappears the moment
 * that state handling changes, and it never existed for a reader arriving by
 * keyboard on a browser whose focus ring is the only thing they rely on.
 * The enhanced ring is an addition to the browser's, never a replacement.
 */
const focusable: React.CSSProperties = { cursor: 'pointer' };

/** 200ms, inside the 150-300ms band. Nothing at all under reduced motion. */
function markTransition(reducedMotion: boolean): string {
  return reducedMotion ? 'none' : 'box-shadow 200ms ease, r 200ms ease, width 200ms ease, height 200ms ease';
}

// ── heatmap ───────────────────────────────────────────────────────────────────

export const Heatmap: React.FC<{
  cells: Cell[];
  onDrill?: (label: string) => void;
  /**
   * §27. Whether the mark's label has to be drawn permanently.
   *
   * `title` is a HOVER tooltip. On a tablet it never appears, so a sighted
   * touch user gets the colour and nothing else — which is §27's "never rely
   * on colour alone" failing silently, in the one place this file already
   * takes seriously enough to ship a table twin for.
   *
   * Defaults to `always` rather than `on-hover`, matching `a11yPointer`'s rule
   * that an unread pointer cannot hover: a desktop operator pays one visible
   * label until their first click, and a tablet operator does not lose the
   * value entirely.
   */
  affordance?: AffordanceVisibility;
}> = ({ cells, onDrill, affordance = 'always' }) => {
  const [hovered, setHovered] = useState<string | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const columns = [...new Set(cells.map((c) => c.column))];
  const rows = [...new Set(cells.map((c) => c.row))];

  return (
    <div>
      <div
        role="img"
        aria-label={`Intensity across ${columns.length} periods, darkest is quietest`}
        style={{
          display: 'grid',
          gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))`,
          // A 2px surface gap between fills, never a border drawn round them.
          gap: 'var(--space-2)',
        }}
      >
        {rows.flatMap((row) =>
          columns.map((column) => {
            const cell = cells.find((c) => c.row === row && c.column === column);
            const key = `${row}/${column}`;
            return (
              <button
                key={key}
                type="button"
                title={cell ? cellLabel(cell) : `${column}: not measured`}
                aria-label={cell ? cellLabel(cell) : `${column}, not measured`}
                onClick={() => cell && onDrill?.(cellLabel(cell))}
                onMouseEnter={() => setHovered(key)}
                onMouseLeave={() => setHovered(null)}
                onFocus={() => setHovered(key)}
                onBlur={() => setHovered(null)}
                // §27. A tap, not only a hover. `mouseenter` does not fire on
                // touch and iOS Safari does not reliably focus a button on tap,
                // so without this the readout below — the accessible twin this
                // file already ships — is reachable by mouse and keyboard and
                // by nothing a tablet operator can do.
                onPointerDown={() => setHovered(key)}
                // §27. A tap, not only a hover. `mouseenter` does not fire on
                // touch and iOS Safari does not reliably focus a button on tap,
                // so without this the readout below — the accessible twin this
                // file already ships — is reachable by mouse and keyboard and
                // by nothing a tablet operator can do.
                data-mark-label={cell ? cellLabel(cell) : `${column}: not measured`}
                data-affordance={affordance}
                style={{
                  ...focusable,
                  // A cell with no reading is the grid colour, not step zero:
                  // "quietest" and "unmeasured" must not draw the same.
                  background: cell ? intensityStep(cell.intensity) : GRID,
                  border: 'none',
                  // 24px is the hit-target floor; the visual mark can be shorter.
                  height: 26,
                  borderRadius: 3,
                  boxShadow: hovered === key ? `0 0 0 2px ${INK.primary}` : 'none',
                  transition: markTransition(reducedMotion),
                  padding: 0,
                }}
              />
            );
          }),
        )}
      </div>
      {/* Selective, not a number on every cell: the two ends of the scale. */}
      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 'var(--space-6)' }}>
        <span style={{ fontSize: 'var(--fs-micro)', color: INK.muted }}>quiet</span>
        <span style={{ fontSize: 'var(--fs-micro)', color: INK.muted }}>
          {hovered ? cells.find((c) => `${c.row}/${c.column}` === hovered)?.label : 'busiest'}
        </span>
      </div>
    </div>
  );
};

export const HeatmapTable: React.FC<{ cells: Cell[] }> = ({ cells }) => (
  <table style={{ width: '100%', fontSize: 'var(--fs-label)', borderCollapse: 'collapse' }}>
    <caption style={{ textAlign: 'left', color: INK.muted, fontSize: 'var(--fs-micro)', paddingBottom: 'var(--space-4)' }}>
      The same values, as text
    </caption>
    <tbody>
      {cells.map((c) => (
        <tr key={`${c.row}/${c.column}`}>
          <th scope="row" style={{ textAlign: 'left', fontWeight: 500, color: INK.secondary, padding: '2px 0' }}>
            {c.column}
          </th>
          <td style={{ textAlign: 'right', color: INK.primary, fontVariantNumeric: 'tabular-nums' }}>{c.label}</td>
        </tr>
      ))}
    </tbody>
  </table>
);

// ── network ───────────────────────────────────────────────────────────────────

/**
 * Nodes on a circle, edges as chords.
 *
 * A force layout looks better and is not reproducible: the same graph settles
 * differently on every render, so an operator cannot say "the one on the left"
 * and be understood a minute later. A circle is stable, and stability is worth
 * more here than elegance.
 */
export const NetworkGraph: React.FC<{ nodes: Node[]; edges: Edge[]; onDrill?: (label: string) => void }> = ({
  nodes,
  edges,
  onDrill,
}) => {
  const [hovered, setHovered] = useState<string | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  // Stable ordering, so colour follows the entity rather than its rank: adding
  // a node must not repaint the ones already on screen.
  const categories = [...new Set(nodes.map((n) => n.category))].sort();
  const place = (i: number) => {
    const angle = (i / Math.max(1, nodes.length)) * Math.PI * 2 - Math.PI / 2;
    return { x: 50 + Math.cos(angle) * 34, y: 50 + Math.sin(angle) * 34 };
  };
  const at = new Map(nodes.map((n, i) => [n.id, place(i)]));

  return (
    <div>
      <svg viewBox="0 0 100 100" style={{ width: '100%', height: 150 }} role="img"
        aria-label={`${nodes.length} items and ${edges.length} declared relationships between them`}>
        {edges.map((e, i) => {
          const a = at.get(e.from);
          const b = at.get(e.to);
          if (!a || !b) return null;
          return (
            <line
              key={`${e.from}-${e.to}-${i}`}
              x1={a.x} y1={a.y} x2={b.x} y2={b.y}
              stroke={GRID}
              strokeWidth={0.6}
              vectorEffect="non-scaling-stroke"
            >
              <title>{e.because}</title>
            </line>
          );
        })}
        {nodes.map((n) => {
          const p = at.get(n.id);
          if (!p) return null;
          const colour = categoryColour(categories.indexOf(n.category));
          return (
            <g key={n.id}>
              <circle
                cx={p.x} cy={p.y} r={hovered === n.id ? 4 : 3}
                fill={colour}
                // A 2px surface ring where marks overlap, not a border.
                stroke="var(--surface)"
                strokeWidth={1}
                tabIndex={0}
                style={{ ...focusable, transition: markTransition(reducedMotion) }}
                onMouseEnter={() => setHovered(n.id)}
                onMouseLeave={() => setHovered(null)}
                onFocus={() => setHovered(n.id)}
                onBlur={() => setHovered(null)}
                onClick={() => onDrill?.(n.label)}
              >
                <title>{`${n.label} — ${n.category}`}</title>
              </circle>
            </g>
          );
        })}
      </svg>
      {/* A legend is always present for two or more categories, and identity is
          never colour alone — the names are here in text. */}
      {categories.length >= 2 && (
        <ul style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-10)', listStyle: 'none', margin: '4px 0 0', padding: 0 }}>
          {categories.map((category, i) => (
            <li key={category} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-5)', fontSize: 'var(--fs-micro)', color: INK.secondary }}>
              <span
                aria-hidden
                style={{ width: 8, height: 8, borderRadius: 2, background: categoryColour(i), flex: '0 0 auto' }}
              />
              {category}
              {i >= CATEGORY.length && <span style={{ color: INK.muted }}> (other)</span>}
            </li>
          ))}
        </ul>
      )}
      {hovered && (
        <p style={{ margin: '4px 0 0', fontSize: 'var(--fs-label)', color: INK.secondary }}>
          {nodes.find((n) => n.id === hovered)?.label}
        </p>
      )}
    </div>
  );
};

export const NetworkTable: React.FC<{ nodes: Node[]; edges: Edge[] }> = ({ nodes, edges }) => (
  <div style={{ fontSize: 'var(--fs-label)', color: INK.secondary }}>
    <ul style={{ margin: 0, paddingLeft: 'var(--space-15)' }}>
      {nodes.map((n) => (
        <li key={n.id}>
          {n.label} <span style={{ color: INK.muted }}>({n.category})</span>
        </li>
      ))}
    </ul>
    {edges.length > 0 && (
      <ul style={{ margin: '6px 0 0', paddingLeft: 'var(--space-15)' }}>
        {edges.map((e, i) => (
          <li key={`${e.from}-${e.to}-${i}`}>
            {nodes.find((n) => n.id === e.from)?.label} → {nodes.find((n) => n.id === e.to)?.label}:{' '}
            {e.because}
          </li>
        ))}
      </ul>
    )}
  </div>
);

// ── timeline ──────────────────────────────────────────────────────────────────

export const Timeline: React.FC<{ events: Event[]; onDrill?: (label: string) => void }> = ({ events, onDrill }) => {
  const [hovered, setHovered] = useState<number | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const first = events[0]?.at ?? 0;
  const last = events[events.length - 1]?.at ?? first;
  const span = last - first || 1;
  const categories = [...new Set(events.map((e) => e.category))].sort();

  return (
    <div>
      <div style={{ position: 'relative', height: 46 }}>
        {/* A solid hairline, one shade off the surface. Never dashed. */}
        <div style={{ position: 'absolute', left: 0, right: 0, top: 22, height: 1, background: GRID }} />
        {events.map((e, i) => {
          const left = `${((e.at - first) / span) * 100}%`;
          return (
            <button
              key={`${e.at}-${i}`}
              type="button"
              title={`${new Date(e.at).toLocaleString()} — ${e.label}`}
              aria-label={`${new Date(e.at).toLocaleString()}, ${e.label}`}
              onClick={() => onDrill?.(e.label)}
              onMouseEnter={() => setHovered(i)}
              onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(i)}
              onBlur={() => setHovered(null)}
              style={{
                ...focusable,
                position: 'absolute',
                left,
                top: 11,
                // 24px hit target around a smaller visible mark.
                width: 24,
                height: 24,
                marginLeft: -12,
                border: 'none',
                background: 'transparent',
                padding: 0,
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <span
                aria-hidden
                style={{
                  width: hovered === i ? 11 : 9,
                  height: hovered === i ? 11 : 9,
                  borderRadius: '50%',
                  background: categoryColour(categories.indexOf(e.category)),
                  boxShadow: '0 0 0 2px #0f1a2a',
                  transition: markTransition(reducedMotion),
                }}
              />
            </button>
          );
        })}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-micro)', color: INK.muted }}>
        <span>{new Date(first).toLocaleTimeString()}</span>
        <span>{new Date(last).toLocaleTimeString()}</span>
      </div>
      {hovered !== null && (
        <p style={{ margin: '4px 0 0', fontSize: 'var(--fs-label)', color: INK.secondary }}>{events[hovered]?.label}</p>
      )}
    </div>
  );
};

export const TimelineTable: React.FC<{ events: Event[] }> = ({ events }) => (
  <ol style={{ margin: 0, paddingLeft: 'var(--space-15)', fontSize: 'var(--fs-label)', color: INK.secondary, display: 'grid', gap: 'var(--space-3)' }}>
    {events.map((e, i) => (
      <li key={`${e.at}-${i}`}>
        <time dateTime={new Date(e.at).toISOString()} style={{ color: INK.muted }}>
          {new Date(e.at).toLocaleTimeString()}
        </time>{' '}
        {e.label}
      </li>
    ))}
  </ol>
);

// ── media ─────────────────────────────────────────────────────────────────────

/** Named MEDIA_ERR_* codes. One generic sentence is not a diagnosis. */
/**
 * What a refused `play()` means, by the name the browser gives it.
 *
 * These are transport refusals, not media errors: a source can be perfectly
 * valid and playback still refused. Keeping them in their own table, separate
 * from MEDIA_FAILURE, is the whole point — the previous code merged them into
 * silence, and an autoplay refusal fires no media error at all.
 */
const PLAY_REFUSAL_REMEDY: Record<string, string> = {
  NotAllowedError:
    'the browser blocks playback until the viewer interacts with the page; press play again after any click, or unmute the tab.',
  NotSupportedError: 'the browser will not play this source at all, whatever the panel reports about its format.',
  AbortError: 'playback was aborted mid-start, usually because a second play or pause arrived while the first was starting.',
  SecurityError: 'the source was blocked for security reasons: nothing was played and nothing was fetched.',
};

const MEDIA_FAILURE: Record<number, { code: string; means: string }> = {
  1: { code: 'MEDIA_ERR_ABORTED', means: 'playback stopped before the data finished loading' },
  2: { code: 'MEDIA_ERR_NETWORK', means: 'the source stopped answering after loading began' },
  3: { code: 'MEDIA_ERR_DECODE', means: 'the data arrived but could not be decoded' },
  4: { code: 'MEDIA_ERR_SRC_NOT_SUPPORTED', means: 'the source is unreachable here, or its format is not playable in this browser' },
};

/** Absent, never zero: an unmeasured fact renders as text, not as a number. */
const NOT_MEASURED = 'not measured';

const fmtMs = (ms: number | null): string =>
  ms === null ? NOT_MEASURED : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;

const fmtClock = (seconds: number | null): string => {
  if (seconds === null || !Number.isFinite(seconds)) return NOT_MEASURED;
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/**
 * Where a source points, for the provenance strip.
 *
 * The origin and the file name — never the query string. A signed URL carries
 * credentials in its query, and this strip exists to be read, screenshotted and
 * quoted in a bug report; echoing the signed part into it would leak exactly what
 * the media-source rules refuse to accept as a username and password. That the
 * query exists at all is still shown, because a reader deciding how much to trust
 * a source needs to know there is one.
 */
function describeSource(src: string): { origin: string; file: string; hasQuery: boolean } {
  const hasQuery = /[?#]/.test(src);
  const path = src.split(/[?#]/)[0] ?? '';
  const file = path.split('/').filter(Boolean).pop() ?? path;
  // A `blob:` URL is a recording living in this tab's memory, and calling it an
  // "app asset" would misstate where the media came from — the one thing this
  // strip exists to state. Caught by looking at the browser render, not by the
  // unit tests: they asserted the categories I had thought of, and this was one
  // I had not.
  if (/^blob:/i.test(src)) return { origin: 'in-memory object URL (this session)', file: file || 'unnamed blob', hasQuery };
  if (!/^https?:\/\//i.test(src) && !src.startsWith('/')) return { origin: 'unrecognised source', file, hasQuery };
  if (!/^https?:\/\//i.test(src)) return { origin: 'app asset', file, hasQuery };
  try {
    const url = new URL(src);
    return { origin: url.origin, file, hasQuery };
  } catch {
    return { origin: 'unparsed source', file, hasQuery };
  }
}

/**
 * An image or a video panel, with what the browser measured about it.
 *
 * `alt` is a required field on the data rather than an optional prop, so a
 * media surface with no description cannot be constructed. A decorative image
 * is not a thing this workspace has: every panel exists because something asked
 * for it, and a panel nobody can describe is one nobody can read aloud.
 *
 * The panel shows three things beyond the frame itself, because an operator
 * deciding what to do with a feed needs all three:
 *
 *  * **What was measured** — natural dimensions, duration, and how long the
 *    source took to produce metadata. Every one of them is read off the element
 *    that actually loaded; a value the browser did not report renders as
 *    `not measured` rather than as a plausible zero. A stream has no finite
 *    duration, and saying `0:00` about it would be a fabrication.
 *  * **A named failure** — the `MediaError` code, not one sentence covering
 *    "wrong URL", "server hung up" and "codec not supported", which are three
 *    different operator actions.
 *  * **Where it came from** — origin and file, with the query string's presence
 *    declared and its contents withheld.
 *
 * Transport is real: the buttons call the element's own methods, and the readout
 * is the element's own clock. Nothing here is simulated, and nothing here claims
 * a supplied URL is a live feed.
 */
export const Media: React.FC<{ media: { src: string; alt: string; kind: 'image' | 'video' } }> = ({ media }) => {
  const ref = useRef<HTMLVideoElement | null>(null);
  const startedAt = useRef<number>(typeof performance !== 'undefined' ? performance.now() : 0);
  const [failure, setFailure] = useState<{ code: number | null } | null>(null);
  const [facts, setFacts] = useState<{ w: number | null; h: number | null; duration: number | null; loadedMs: number | null }>(
    { w: null, h: null, duration: null, loadedMs: null },
  );
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [rate, setRate] = useState(1);
  const [clock, setClock] = useState(0);
  // A refused play() is its own fact. It is *not* covered by the element's error
  // path: the browser refusing autoplay fires no error event at all, so the
  // rejected promise is the only signal that anything went wrong.
  const [playRefusal, setPlayRefusal] = useState<{ name: string } | null>(null);

  // A new source is a new measurement: nothing about the old one carries over,
  // including its failure and any refusal to play it.
  useEffect(() => {
    setFailure(null);
    setPlayRefusal(null);
    setFacts({ w: null, h: null, duration: null, loadedMs: null });
    setPlaying(false);
    setMuted(false);
    setRate(1);
    setClock(0);
    startedAt.current = typeof performance !== 'undefined' ? performance.now() : 0;
  }, [media.src, media.kind]);

  const elapsed = () => {
    if (typeof performance === 'undefined') return null;
    const ms = performance.now() - startedAt.current;
    return Number.isFinite(ms) && ms >= 0 ? ms : null;
  };

  const onImageLoad = (e: React.SyntheticEvent<HTMLImageElement>) => {
    const el = e.currentTarget;
    setFacts({ w: el.naturalWidth || null, h: el.naturalHeight || null, duration: null, loadedMs: elapsed() });
  };

  const onVideoMetadata = (e: React.SyntheticEvent<HTMLVideoElement>) => {
    const el = e.currentTarget;
    // `duration` is NaN until metadata arrives and stays Infinity for a live
    // stream: both are "not measured", and neither is zero.
    const duration = Number.isFinite(el.duration) ? el.duration : null;
    setFacts({ w: el.videoWidth || null, h: el.videoHeight || null, duration, loadedMs: elapsed() });
  };

  const onMediaError = (e: React.SyntheticEvent<HTMLVideoElement | HTMLImageElement>) => {
    const code = (e.currentTarget as HTMLVideoElement).error?.code ?? null;
    setFailure({ code });
  };

  const play = () => {
    const el = ref.current;
    if (!el) return;
    if (el.paused) {
      // The only signal here is the returned promise. A refusal (autoplay policy,
      // an unsupported source, an aborted load) fires no `error` event on the
      // element, so swallowing it would leave the operator with a paused player
      // and no explanation. The rejection is therefore displayed by name.
      const attempt = el.play();
      if (attempt && typeof attempt.then === 'function') {
        attempt.then(
          () => setPlayRefusal(null),
          (err: unknown) => setPlayRefusal({ name: (err as { name?: string })?.name ?? 'Error' }),
        );
      }
    } else {
      el.pause();
    }
  };

  const seekBy = (seconds: number) => {
    const el = ref.current;
    if (!el || !Number.isFinite(el.currentTime)) return;
    const upper = Number.isFinite(el.duration) ? el.duration : el.currentTime + Math.abs(seconds);
    el.currentTime = Math.min(Math.max(el.currentTime + seconds, 0), upper);
    setClock(el.currentTime);
  };

  const toggleMute = () => {
    const el = ref.current;
    if (!el) return;
    el.muted = !el.muted;
    setMuted(el.muted);
  };

  const cycleRate = () => {
    const el = ref.current;
    if (!el) return;
    const next = rate === 0.5 ? 1 : rate === 1 ? 1.5 : rate === 1.5 ? 2 : 0.5;
    el.playbackRate = next;
    setRate(next);
  };

  const described = media.kind === 'video'
    ? 'This video source could not be played'
    : 'This image source could not be loaded';
  const failureName = failure ? (failure.code !== null ? MEDIA_FAILURE[failure.code] : undefined) : undefined;

  const source = describeSource(media.src);

  /**
   * One fact: label immediately left of its value.
   *
   * The first version used `justify-content: space-between` inside each cell, so
   * on a wide panel a value sat at the far right edge of its cell while its label
   * sat at the far left — the eye paired `Source` with the *next* row's value, and
   * a screenshot of the real render made that obvious in a way the unit tests
   * could not (they query by `data-fact`, which is immune to the mistake). A
   * fixed label column and a left-aligned value keep the pair together and the
   * column straight at every width.
   */
  const factRow = (label: string, value: string, title?: string) => (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(60px, max-content) 1fr', gap: 10,
      alignItems: 'baseline', minWidth: 0 }}>
      <dt style={{ color: INK.secondary, fontSize: 'var(--fs-label)', whiteSpace: 'nowrap' }}>{label}</dt>
      <dd
        title={title}
        data-fact={label.replace(/\s+/g, '-').toLowerCase()}
        style={{ margin: 0, fontFamily: 'ui-monospace, monospace', fontVariantNumeric: 'tabular-nums',
          fontSize: 'var(--fs-label)', color: value === NOT_MEASURED ? INK.secondary : INK.primary,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
      >
        {value}
      </dd>
    </div>
  );

  /**
   * A transport control. `content` is a node rather than a string because the
   * glyphs used to be Unicode characters (a play triangle, a pause pair, two
   * speaker faces). A character cannot inherit currentColor, so it ignored hover,
   * disabled and the theme, and a screen reader announced it literally. The
   * accessible name was always the aria-label; these are now SVGs, which is the
   * same fix the enterprise pages already carry a test for. Note for editors: the
   * emoji ratchet scans comments too, so do not paste the old characters back in
   * here — name them, as this sentence does.
   */
  const transportButton = (label: string, onClick: () => void, content: React.ReactNode) => (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      style={{
        minHeight: 28, padding: '0 8px', borderRadius: 4, border: `1px solid ${GRID}`,
        background: 'transparent', color: INK.primary, cursor: 'pointer',
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        fontVariantNumeric: 'tabular-nums',
      }}
    >
      {content}
    </button>
  );

  return (
    <div data-media-kind={media.kind} style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
      {playRefusal && !failure && (
        <p
          role="status"
          data-play-refusal={playRefusal.name}
          style={{ color: INK.secondary, fontSize: 'var(--fs-body)', lineHeight: 1.6, marginTop: 4 }}
        >
          The browser refused to start playback ({playRefusal.name}).{' '}
          {PLAY_REFUSAL_REMEDY[playRefusal.name] ??
            'The media may be sound and the browser may still decline to play it without a direct interaction.'}
        </p>
      )}
      {failure ? (
        <p role="alert" style={{ color: INK.secondary, fontSize: 'var(--fs-body)', lineHeight: 1.6 }}>
          {described}
          {failureName ? (
            <>. The browser reported <span style={{ fontFamily: 'ui-monospace, monospace' }}>{failureName.code}</span>{' '}
              — {failureName.means}.</>
          ) : (
            '. The browser did not report a media error code, so the cause is not measured.'
          )}
        </p>
      ) : media.kind === 'video' ? (
        <video
          ref={ref}
          src={media.src}
          controls
          playsInline
          preload="metadata"
          onError={onMediaError}
          onLoadedMetadata={onVideoMetadata}
          onTimeUpdate={(e) => setClock(e.currentTarget.currentTime)}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          aria-label={media.alt}
          style={{ width: '100%', borderRadius: 6, background: 'rgba(0, 0, 0, .55)', maxHeight: 180 }}
        />
      ) : (
        <img
          src={media.src}
          alt={media.alt}
          onLoad={onImageLoad}
          onError={onMediaError}
          style={{ width: '100%', borderRadius: 6, maxHeight: 180, objectFit: 'contain' }}
        />
      )}

      {media.kind === 'video' && !failure && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexWrap: 'wrap' }} role="group" aria-label="Playback controls">
          {transportButton(
            playing ? 'Pause' : 'Play',
            play,
            playing ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />,
          )}
          {transportButton('Back 5 seconds', () => seekBy(-5), <span style={{ fontSize: 'var(--fs-label)' }}>−5s</span>)}
          {transportButton('Forward 5 seconds', () => seekBy(5), <span style={{ fontSize: 'var(--fs-label)' }}>+5s</span>)}
          {transportButton(
            muted ? 'Unmute' : 'Mute',
            toggleMute,
            muted ? <VolumeX size={14} aria-hidden /> : <Volume2 size={14} aria-hidden />,
          )}
          {transportButton(
            `Playback speed ${rate}x, click to change`,
            cycleRate,
            <span style={{ fontSize: 'var(--fs-label)' }}>{rate}×</span>,
          )}
          <span style={{ marginLeft: 'auto', fontFamily: 'ui-monospace, monospace', fontSize: 'var(--fs-label)',
            fontVariantNumeric: 'tabular-nums', color: INK.secondary }} data-media-clock>
            {fmtClock(clock)} / {fmtClock(facts.duration)}
          </span>
        </div>
      )}

      <dl
        role="group"
        aria-label="Measured media facts"
        style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '3px 20px', margin: 0 }}
      >
        {/* Titles carry the displayed value, never the raw source: a signed URL's
            query is withheld from this panel, and a tooltip is part of the panel. */}
        {factRow('Source', source.origin, source.origin)}
        {/* The file name gets the row to itself: it is the value an operator copies
            into a ticket, and it was the one truncating to `library-gold-he…`. */}
        {factRow('File', source.file, source.file)}
        {factRow('Kind', media.kind, 'the panel kind this surface was opened as')}
        {factRow(media.kind === 'video' ? 'Frame' : 'Pixels', facts.w && facts.h ? `${facts.w} × ${facts.h}` : NOT_MEASURED,
          'natural dimensions reported by the loaded media')}
        {factRow('Duration', media.kind === 'video' ? fmtClock(facts.duration) : 'still image',
          'a stream reports no finite duration, which is not the same as zero')}
        {factRow('Metadata in', fmtMs(facts.loadedMs), 'measured from mount to the load/metadata event')}
        {source.hasQuery && factRow('Query string', 'present, not displayed', 'signed URLs carry credentials; the value is withheld')}
      </dl>

      <p style={{ margin: 0, fontSize: 'var(--fs-label)', lineHeight: 1.5, color: INK.secondary }}>
        Operator-supplied browser media. A supplied URL is not evidence that a stream is live, and this
        panel does not claim to be a CCTV, RTSP or NVR integration.
      </p>
    </div>
  );
};

export const OTHER_CATEGORY_COLOUR = OTHER;


// ── §21 surfaces ──────────────────────────────────────────────────────────────

/**
 * A projected mesh, drawn as SVG polygons rather than on a GPU.
 *
 * `surface3d.ts` does the maths and hands back quads already ordered back to
 * front, so painting them in order IS the depth buffer. That is why this needs
 * no WebGL and no dependency — and why `projection.ts` can go on reporting
 * `webgl` as unavailable without the capability being blocked on it.
 *
 * A refused verdict renders nothing and says why. Drawing a surface the
 * `warrants3D` rules rejected would make the rules decoration.
 */
export const Surface3D: React.FC<{ grid: SurfaceGrid; width?: number; height?: number }> = ({
  grid,
  width = 320,
  height = 200,
}) => {
  const verdict = warrants3D(grid);
  const faces = verdict.warranted
    ? meshFaces(grid, {
        camera: { ...DEFAULT_CAMERA, scale: Math.min(width, height) * 0.72, centre: { x: width / 2, y: height / 2 } },
      })
    : [];

  if (!verdict.warranted) {
    return (
      <p style={{ margin: 0, fontSize: 'var(--fs-body)', lineHeight: 1.6, color: INK.secondary }} data-surface3d="refused">
        {describeSurface(grid, [])}
      </p>
    );
  }

  const values = faces.map((f) => f.value);
  const lo = Math.min(...values);
  const span = Math.max(...values) - lo || 1;
  const dropped = expectedFaceCount(grid) - faces.length;

  return (
    <figure style={{ margin: 0 }}>
      <svg
        width="100%"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={describeSurface(grid, faces)}
        data-surface3d="drawn"
        data-faces={faces.length}
        data-dropped={dropped}
      >
        {faces.map((face, i) => (
          <polygon
            key={i}
            points={face.corners.map((c) => `${c.x.toFixed(2)},${c.y.toFixed(2)}`).join(' ')}
            fill={surfaceInk((face.value - lo) / span)}
            stroke={GRID}
            strokeWidth={0.5}
          />
        ))}
      </svg>
      <figcaption style={{ fontSize: 'var(--fs-label)', lineHeight: 1.5, color: INK.secondary, marginTop: 'var(--space-4)' }}>
        {describeSurface(grid, faces)}
      </figcaption>
    </figure>
  );
};

/**
 * The colour ramp for a face.
 *
 * Height already encodes the value, so colour is a redundant second channel
 * rather than the only one — which is the opposite of the heatmap's problem and
 * the reason this ramp can be gentle. The table twin below is still mandatory:
 * neither height nor hue is readable to a screen reader.
 */
export const SURFACE_INK_HUE = 212;
export const SURFACE_INK_HUE_SPAN = 34;
export const SURFACE_INK_SATURATION = 62;
/**
 * The floor is MEASURED, not chosen.
 *
 * At the 26% this started as, the darkest faces sat at 1.65:1 against the
 * panel — a trough would have been indistinguishable from a hole, which is
 * precisely the claim `surface3d.ts` exists to make. 44% is the first step
 * clearing `NON_TEXT_FLOOR`, and a test derives that rather than trusting it.
 */
export const SURFACE_INK_MIN_LIGHT = 44;
export const SURFACE_INK_MAX_LIGHT = 72;

export function surfaceInk(t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  const light = SURFACE_INK_MIN_LIGHT + clamped * (SURFACE_INK_MAX_LIGHT - SURFACE_INK_MIN_LIGHT);
  return `hsl(${SURFACE_INK_HUE - clamped * SURFACE_INK_HUE_SPAN} ${SURFACE_INK_SATURATION}% ${light}%)`;
}

/** The same colour as hex, so contrast can be measured against the palette. */
export function surfaceInkHex(t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  const h = SURFACE_INK_HUE - clamped * SURFACE_INK_HUE_SPAN;
  const l = (SURFACE_INK_MIN_LIGHT + clamped * (SURFACE_INK_MAX_LIGHT - SURFACE_INK_MIN_LIGHT)) / 100;
  const sat = SURFACE_INK_SATURATION / 100;
  const a = sat * Math.min(l, 1 - l);
  const f = (n: number) => {
    const k = (n + h / 30) % 12;
    const v = l - a * Math.max(-1, Math.min(k - 3, Math.min(9 - k, 1)));
    return Math.round(v * 255)
      .toString(16)
      .padStart(2, '0');
  };
  return `#${f(0)}${f(8)}${f(4)}`;
}

/**
 * The table twin, and it is not optional.
 *
 * A surface encodes in height and hue, and a keyboard-only screen reader has
 * neither. A hole is rendered as the words "no data" rather than as an empty
 * cell, because an empty cell reads as a formatting accident.
 */
export const SurfaceTable: React.FC<{ grid: SurfaceGrid }> = ({ grid }) => (
  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-label)'}}>
    <caption style={{ captionSide: 'top', textAlign: 'left', color: INK.secondary, paddingBottom: 'var(--space-4)' }}>
      {grid.zLabel ?? 'value'} by {grid.xLabel ?? 'x'} and {grid.yLabel ?? 'y'}
    </caption>
    <thead>
      <tr>
        <th scope="col" style={{ textAlign: 'left', color: INK.secondary }}>
          {grid.yLabel ?? 'y'}
        </th>
        {grid.xs.map((x) => (
          <th key={x} scope="col" style={{ textAlign: 'right', color: INK.secondary }}>
            {x}
          </th>
        ))}
      </tr>
    </thead>
    <tbody>
      {grid.ys.map((y, yi) => (
        <tr key={y}>
          <th scope="row" style={{ textAlign: 'left', color: INK.secondary }}>
            {y}
          </th>
          {grid.xs.map((x, xi) => {
            const value = grid.z[yi]?.[xi];
            return (
              <td key={x} style={{ textAlign: 'right', color: INK.secondary }}>
                {value === null || value === undefined ? 'no data' : value.toFixed(4)}
              </td>
            );
          })}
        </tr>
      ))}
    </tbody>
  </table>
);
