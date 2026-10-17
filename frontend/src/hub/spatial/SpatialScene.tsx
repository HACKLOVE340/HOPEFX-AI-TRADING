/**
 * SpatialScene.tsx — a measurable 3D scene, drawn on a 2D canvas.
 *
 * This is the composition layer the owner asked for: *"some parts might be 3-D or any other
 * annotation"*. It is **not** a new rendering engine. The projection is `hub/surface3d.ts` —
 * the same orthographic camera that draws the volatility surface, deliberately parallel rather
 * than perspective, because a perspective projection makes two equal values render at different
 * sizes depending on where they sit. On a surface that is a claim, not a look.
 *
 * What this adds is a *graph*: nodes with a position in space, edges that are only ever drawn
 * from data the caller supplies, and annotations anchored to the projected point rather than
 * floated over it.
 *
 * Honesty rules, carried from the rest of the programme:
 *   - nothing moves on its own unless the reader moves it (`prefers-reduced-motion` removes the
 *     idle drift entirely rather than shortening it);
 *   - an edge is drawn because the caller found a verified relation, never to fill space;
 *   - a node's radius is a value the caller measured, not decoration;
 *   - when the pointer is not over the scene and nothing is selected nothing animates, so a
 *     dashboard with six of these costs six static draws, not six animation loops.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DEFAULT_CAMERA, MAX_PITCH, project, type Camera, type Point3 } from '../surface3d';
import { resolvePaint } from '../../lib/tokenColor';

export interface SpatialNode {
  readonly id: string;
  readonly label: string;
  /** Grouping token — drives the colour. `dept` / `agent` / `action` / `risk` … */
  readonly kind: string;
  readonly position: Point3;
  /** Base radius in scene units. Callers derive this from a measured count. */
  readonly size: number;
  /** One measured number drawn in the annotation, already formatted. */
  readonly metric?: string;
  /** Whether this record is measured (`true`) or declared-but-unverified (`false`). */
  readonly measured?: boolean;
}

export interface SpatialEdge {
  readonly from: string;
  readonly to: string;
  /** Why the edge exists — shown on hover. Never a generic "related". */
  readonly kind: string;
}

export interface SpatialSceneProps {
  readonly nodes: readonly SpatialNode[];
  readonly edges: readonly SpatialEdge[];
  readonly selectedId?: string | null;
  readonly onSelect?: (id: string | null) => void;
  /** Height of the drawing surface in CSS pixels. */
  readonly height?: number;
  /** Accessible description; required, because a canvas is opaque to a screen reader. */
  readonly describe: string;
  /** Word shown when there is nothing to draw. */
  readonly emptyLabel?: string;
}

const PALETTE: Record<string, { fill: string; ring: string; ink: string }> = {
  dept: { fill: 'var(--accent)', ring: 'var(--accent)', ink: 'var(--text-strong)' },
  agent: { fill: 'var(--link)', ring: 'var(--link)', ink: 'var(--text-strong)' },
  action: { fill: 'var(--gain)', ring: 'var(--gain)', ink: 'var(--text-strong)' },
  risk: { fill: 'var(--loss)', ring: 'var(--loss)', ink: 'var(--text-strong)' },
  default: { fill: 'var(--text-dim)', ring: 'var(--border)', ink: 'var(--text)' },
};

/**
 * Resolve a CSS custom property to a concrete colour — canvas cannot read `var()`.
 *
 * This used to be a second resolver with its own literal fallback, which is the
 * defect `lib/tokenColor.ts` exists to prevent: two seams drift, and the fallback
 * becomes a colour the theme can never reach.
 */
const resolveInk = (token: string, el: HTMLElement | null): string => resolvePaint(token, el ?? undefined);

/**
 * Normalise positions into a unit cube centred on the origin.
 *
 * The projection is orthographic, so a scene whose coordinates span 4 000 units and one that
 * spans 4 look identical once scaled — but only if the scale is computed from the data. A fixed
 * scale would clip a wide registry and shrink a small one into a dot.
 */
function normalise(nodes: readonly SpatialNode[]): { points: Map<string, Point3>; span: number } {
  const points = new Map<string, Point3>();
  if (!nodes.length) return { points, span: 1 };
  const xs = nodes.map((n) => n.position.x);
  const ys = nodes.map((n) => n.position.y);
  const zs = nodes.map((n) => n.position.z);
  const mid = (v: number[]) => (Math.min(...v) + Math.max(...v)) / 2;
  const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), Math.max(...zs) - Math.min(...zs), 1);
  const cx = mid(xs);
  const cy = mid(ys);
  const cz = mid(zs);
  for (const node of nodes) {
    points.set(node.id, {
      x: (node.position.x - cx) / span,
      y: (node.position.y - cy) / span,
      z: (node.position.z - cz) / span,
    });
  }
  return { points, span };
}

interface Placed {
  node: SpatialNode;
  screen: { x: number; y: number; depth: number };
  radius: number;
}

export const SpatialScene: React.FC<SpatialSceneProps> = ({
  nodes,
  edges,
  selectedId = null,
  onSelect,
  height = 420,
  describe,
  emptyLabel = 'Nothing to draw — no measured records were returned.',
}) => {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [camera, setCamera] = useState<Camera>({ ...DEFAULT_CAMERA, scale: 1 });
  const [hovered, setHovered] = useState<string | null>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState(1);
  const dragRef = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);
  const placedRef = useRef<Placed[]>([]);
  const [visible, setVisible] = useState(true);
  const reducedMotion = useMemo(
    () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches,
    [],
  );

  const { points } = useMemo(() => normalise(nodes), [nodes]);

  // The wrap element exists only once there is something to draw (the empty state is a different
  // tree). Observers attached on first mount therefore attached to nothing when a board opened
  // empty, and the canvas that appeared with the first record stayed 0×0 — blank forever. Re-attach
  // when the wrap enters or leaves the tree.
  const hasNodes = nodes.length > 0;

  // ── size tracking ───────────────────────────────────────────────────────────
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasNodes]);

  // ── offscreen suspension: a scene nobody is looking at does not redraw ──────
  useEffect(() => {
    const el = wrapRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(([entry]) => setVisible(Boolean(entry?.isIntersecting)), { rootMargin: '120px' });
    io.observe(el);
    return () => io.disconnect();
  }, [hasNodes]);

  // ── draw ────────────────────────────────────────────────────────────────────
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !size.w || !size.h || !visible) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    // The backing store carries the resolution; the CSS box stays 100%×100% of the wrapper. Writing
    // the measured width back onto the element made the wrapper measure the canvas, which made the
    // canvas wider, which the wrapper measured again — three pages ran to 2.3 million pixels wide.
    canvas.width = Math.round(size.w * dpr);
    canvas.height = Math.round(size.h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.w, size.h);

    const root = wrapRef.current;
    const ink = {
      hairline: resolveInk('var(--hairline)', root),
      border: resolveInk('var(--border)', root),
      faint: resolveInk('var(--text-faint)', root),
      dim: resolveInk('var(--text-dim)', root),
      strong: resolveInk('var(--text-strong)', root),
      surface: resolveInk('var(--surface)', root),
    };

    // Normalised coordinates live in [-0.5, 0.5], so the multiplier IS the drawn diameter.
    // 0.36 left three quarters of the canvas empty; 0.78 fills it without touching the labels.
    const base = Math.min(size.w, size.h) * 0.78 * zoom;
    const cam: Camera = {
      yaw: camera.yaw,
      pitch: camera.pitch,
      scale: base,
      centre: { x: size.w / 2, y: size.h / 2 },
    };

    // ── the floor ────────────────────────────────────────────────────────────
    // A grid on the ground plane is the depth cue that makes an orthographic scene readable
    // without perspective exaggeration. It is drawn from the same projection, at z = -0.5.
    ctx.lineWidth = 1;
    ctx.strokeStyle = ink.hairline;
    ctx.globalAlpha = 0.9;
    for (let i = -4; i <= 4; i += 1) {
      const t = i / 8;
      const a = project({ x: t, y: -0.5, z: -0.5 }, cam);
      const b = project({ x: t, y: 0.5, z: -0.5 }, cam);
      const c = project({ x: -0.5, y: t, z: -0.5 }, cam);
      const d = project({ x: 0.5, y: t, z: -0.5 }, cam);
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.lineTo(d.x, d.y); ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // ── edges ────────────────────────────────────────────────────────────────
    // Drawn before the nodes so a link never sits on top of the thing it links.
    ctx.strokeStyle = ink.border;
    ctx.lineWidth = 1;
    for (const edge of edges) {
      const a3 = points.get(edge.from);
      const b3 = points.get(edge.to);
      if (!a3 || !b3) continue;
      const a = project(a3, cam);
      const b = project(b3, cam);
      const touchesSelection = selectedId === edge.from || selectedId === edge.to;
      ctx.globalAlpha = touchesSelection ? 0.95 : 0.34;
      ctx.lineWidth = touchesSelection ? 1.6 : 1;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // ── nodes, farthest first ────────────────────────────────────────────────
    const projected: Placed[] = nodes.map((node) => {
      const p3 = points.get(node.id) ?? { x: 0, y: 0, z: 0 };
      const screen = project(p3, cam);
      // Depth reads as scale, but only gently: radius is a measurement, and a 40 % swing for
      // being at the back would misstate it.
      const radius = Math.max(2.5, node.size * (0.62 + 0.38 * (screen.depth + 0.6)));
      return { node, screen, radius };
    });
    projected.sort((a, b) => a.screen.depth - b.screen.depth);
    placedRef.current = projected;

    for (const p of projected) {
      const palette = PALETTE[p.node.kind] ?? PALETTE.default ?? { fill: 'var(--text-dim)', ring: 'var(--border)', ink: 'var(--text)' };
      const isSel = selectedId === p.node.id;
      const isHover = hovered === p.node.id;
      const alpha = p.node.measured === false ? 0.55 : 1;

      ctx.globalAlpha = alpha;
      const grad = ctx.createRadialGradient(
        p.screen.x - p.radius * 0.3,
        p.screen.y - p.radius * 0.35,
        p.radius * 0.15,
        p.screen.x,
        p.screen.y,
        p.radius,
      );
      grad.addColorStop(0, resolveInk(palette.fill, root));
      grad.addColorStop(1, ink.surface);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(p.screen.x, p.screen.y, p.radius, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = resolveInk(palette.ring, root);
      ctx.lineWidth = isSel ? 2.4 : isHover ? 1.8 : 1;
      ctx.globalAlpha = isSel || isHover ? 1 : 0.7;
      ctx.beginPath();
      ctx.arc(p.screen.x, p.screen.y, p.radius, 0, Math.PI * 2);
      ctx.stroke();

      // Declared-but-unverified records get a dashed ring: the shape says "not measured"
      // before the reader has clicked anything.
      if (p.node.measured === false) {
        ctx.setLineDash([2, 3]);
        ctx.globalAlpha = 0.8;
        ctx.beginPath();
        ctx.arc(p.screen.x, p.screen.y, p.radius + 3, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.globalAlpha = 1;
    }

    // ── annotations ──────────────────────────────────────────────────────────
    // Labels are anchored to the projected 3D point with a leader line, and placed with a greedy
    // collision pass so two plates never overlap. The selected node always wins a slot.
    // How many plates fit is a function of the canvas, not a constant. Eight labels on a 500px
    // panel is a wall of overlapping text; the same eight on 1200px is fine. Selected and hovered
    // always keep a slot.
    // Four is the smallest board that is still a board: a watchlist of four symbols on a narrow
    // panel labelled three of them and left the fourth unnamed. Collisions still drop a plate.
    // The old ladder (4 / 7 / 10) was tuned for eight plates. A twelve-record board on a wide
    // canvas kept ten names and left two plates unnamed for no reason other than the constant.
    // The cap now grows with the canvas; the collision pass below still drops anything that
    // would overlap, so a raised cap can only add labels that actually fit.
    const budget = Math.max(size.w < 640 ? 4 : size.w < 900 ? 7 : 10, Math.round(size.w / 90));
    const annotate: Placed[] = projected
      .filter((p) => p.node.id === selectedId || p.node.id === hovered)
      // Biggest first: the objects that carry the most measurement get the labels. Sorting by
    // depth labelled a satellite while the equity node sat unnamed.
    .concat(projected.slice().sort((a, b) => b.radius - a.radius).slice(0, budget));

    const placedRects: { x: number; y: number; w: number; h: number }[] = [];
    const overlaps = (r: { x: number; y: number; w: number; h: number }) =>
      placedRects.some((q) => r.x < q.x + q.w && r.x + r.w > q.x && r.y < q.y + q.h && r.y + r.h > q.y);

    ctx.font = '600 12px ui-monospace, SFMono-Regular, Menlo, monospace';
    ctx.textBaseline = 'middle';
    for (const p of annotate) {
      const label = p.node.metric ? `${p.node.label} · ${p.node.metric}` : p.node.label;
      const w = Math.min(210, ctx.measureText(label).width + 16);
      const h = 19;
      const away = p.screen.x < size.w / 2 ? 1 : -1;
      // Three candidate slots per node: above-away, below-away, then above on the inward side.
      // Trying one slot and dropping the label loses records in a dense scene — the reader then
      // cannot tell a missing label from a missing node.
      const candidates = [
        { ax: p.screen.x + away * (p.radius + 14), ay: p.screen.y - (p.radius + 16) },
        { ax: p.screen.x + away * (p.radius + 14), ay: p.screen.y + (p.radius + 16) },
        { ax: p.screen.x - away * (p.radius + 14), ay: p.screen.y - (p.radius + 16) },
        { ax: p.screen.x - away * (p.radius + 14), ay: p.screen.y + (p.radius + 16) },
        { ax: p.screen.x - (p.radius + 14), ay: p.screen.y },
        { ax: p.screen.x + (p.radius + 14), ay: p.screen.y },
        // Two rings of distance: a label squeezed by its neighbour can usually sit one plate
        // further out, and a plate that keeps its anchor is worth the extra leader line.
        { ax: p.screen.x + away * (p.radius + 42), ay: p.screen.y - (p.radius + 40) },
        { ax: p.screen.x + away * (p.radius + 42), ay: p.screen.y + (p.radius + 40) },
        { ax: p.screen.x - (p.radius + 42), ay: p.screen.y + (p.radius + 40) },
      ];
      let ax = 0;
      let ay = 0;
      let rect = { x: 0, y: 0, w: 0, h: 0 };
      let slot: { ax: number; ay: number } | null = null;
      for (const c of candidates) {
        // The plate sits on the side of the anchor the leader points away from.
        const out = c.ax >= p.screen.x ? 1 : -1;
        const x = out === 1 ? c.ax : c.ax - w;
        const candidateRect = { x, y: c.ay - h / 2, w, h };
        if (overlaps(candidateRect)) continue;
        slot = c;
        ax = c.ax;
        ay = c.ay;
        rect = candidateRect;
        break;
      }
      if (!slot) continue;
      // Keep the plate on the canvas. A label that runs off the edge is a label nobody can read.
      if (rect.x + rect.w > size.w - 6) rect = { ...rect, x: size.w - 6 - rect.w };
      if (rect.x < 6) rect = { ...rect, x: 6 };
      placedRects.push(rect);

      ctx.strokeStyle = ink.dim;
      ctx.globalAlpha = 0.7;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(p.screen.x, p.screen.y);
      ctx.lineTo(ax, ay);
      ctx.lineTo(ax >= p.screen.x ? rect.x : rect.x + rect.w, ay);
      ctx.stroke();

      ctx.globalAlpha = 0.96;
      ctx.fillStyle = ink.surface;
      ctx.beginPath();
      ctx.roundRect(rect.x, rect.y, rect.w, rect.h, 3);
      ctx.fill();
      ctx.strokeStyle = ink.border;
      ctx.globalAlpha = 1;
      ctx.stroke();

      ctx.fillStyle = p.node.measured === false ? ink.faint : ink.strong;
      ctx.fillText(label, rect.x + 7, ay);
    }
  }, [nodes, edges, points, camera, zoom, size, visible, hovered, selectedId]);

  // ── pointer + keyboard ──────────────────────────────────────────────────────
  const hitTest = useCallback((clientX: number, clientY: number): string | null => {
    const rect = canvasRef.current?.getBoundingClientRect();
    if (!rect) return null;
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    let best: { id: string; d: number } | null = null;
    for (const p of placedRef.current) {
      const d = Math.hypot(p.screen.x - x, p.screen.y - y);
      if (d <= Math.max(p.radius, 9) && (!best || d < best.d)) best = { id: p.node.id, d };
    }
    return best?.id ?? null;
  }, []);

  const onPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    (e.target as HTMLCanvasElement).setPointerCapture?.(e.pointerId);
    dragRef.current = { x: e.clientX, y: e.clientY, yaw: camera.yaw, pitch: camera.pitch };
  };

  const onPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    if (drag) {
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      setCamera((c) => ({
        ...c,
        yaw: drag.yaw + dx * 0.006,
        pitch: Math.max(-MAX_PITCH, Math.min(MAX_PITCH, drag.pitch + dy * 0.004)),
      }));
      return;
    }
    setHovered(hitTest(e.clientX, e.clientY));
  };

  const onPointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag) return;
    const moved = Math.hypot(e.clientX - drag.x, e.clientY - drag.y);
    if (moved < 4) onSelect?.(hitTest(e.clientX, e.clientY));
  };

  const onWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    // Prevent the page scrolling out from under the scene while the reader is zooming it.
    e.preventDefault();
    setZoom((z) => Math.max(0.45, Math.min(3.2, z * (e.deltaY > 0 ? 0.92 : 1.08))));
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLCanvasElement>) => {
    if (e.key === 'Escape') { onSelect?.(null); return; }
    const ordered = placedRef.current;
    if (!ordered.length) return;
    const idx = ordered.findIndex((p) => p.node.id === selectedId);
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      e.preventDefault();
      onSelect?.(ordered[(idx + 1 + ordered.length) % ordered.length]?.node.id ?? null);
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      e.preventDefault();
      onSelect?.(ordered[(idx - 1 + ordered.length) % ordered.length]?.node.id ?? null);
    } else if (e.key === 'Enter' && selectedId) {
      e.preventDefault();
      onSelect?.(selectedId);
    }
  };

  const reset = () => { setCamera({ ...DEFAULT_CAMERA, scale: 1 }); setZoom(1); };

  if (!nodes.length) {
    return (
      <div style={{ height, display: 'grid', placeItems: 'center', border: '1px solid var(--border)', borderRadius: 'var(--r-md)', color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>
        {emptyLabel}
      </div>
    );
  }

  return (
    <div
      ref={wrapRef}
      style={{ position: 'relative', width: '100%', minWidth: 0, height, border: '1px solid var(--border)', borderRadius: 'var(--r-md)', background: 'var(--surface)', overflow: 'hidden' }}
    >
      <canvas
        ref={canvasRef}
        role="application"
        aria-label={describe}
        tabIndex={0}
        style={{ position: 'absolute', inset: 0, display: 'block', width: '100%', height: '100%', cursor: dragRef.current ? 'grabbing' : 'grab', touchAction: 'none' }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={() => setHovered(null)}
        onWheel={onWheel}
        onKeyDown={onKeyDown}
        onDoubleClick={reset}
      />
      <div style={{ position: 'absolute', right: 8, top: 8, display: 'flex', gap: 4 }}>
        <button
          type="button"
          onClick={() => setZoom((z) => Math.min(3.2, z * 1.15))}
          aria-label="Zoom in"
          style={hudButton}
        >+</button>
        <button type="button" onClick={() => setZoom((z) => Math.max(0.45, z * 0.87))} aria-label="Zoom out" style={hudButton}>−</button>
        <button type="button" onClick={reset} aria-label="Reset view" style={hudButton}>⌂</button>
      </div>
      <div
        data-testid="spatial-scene-hud"
        data-zoom={zoom.toFixed(3)}
        style={{ position: 'absolute', left: 8, bottom: 6, fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', fontFamily: 'ui-monospace, monospace' }}
      >
        {/* The view's own state, in the page. A canvas redraw is invisible to a screen reader,
            a DOM reader and a test; the zoom level the buttons actually set is not. */}
        zoom <span data-testid="spatial-zoom-readout">{Math.round(zoom * 100)}%</span>
        &nbsp; · drag · orbit &nbsp; wheel · zoom &nbsp; ← → · walk &nbsp; esc · clear
        {reducedMotion ? ' · motion reduced' : ''}
      </div>
    </div>
  );
};

const hudButton: React.CSSProperties = {
  width: 24,
  height: 24,
  display: 'grid',
  placeItems: 'center',
  background: 'var(--surface)',
  color: 'var(--text-dim)',
  border: '1px solid var(--border)',
  borderRadius: 4,
  fontSize: 'var(--fs-body)',
  lineHeight: 1,
  cursor: 'pointer',
};

export default SpatialScene;
