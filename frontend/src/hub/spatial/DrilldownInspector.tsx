/**
 * DrilldownInspector.tsx — the record panel that keeps going.
 *
 * A line list on the left, the selected record on the right, and a breadcrumb above it that shows
 * every level the reader has descended. Nothing here caps depth: a department opens to its agents,
 * an agent to its actions, an action to its permission row, that row to the reason it is refused,
 * and that reason to the source that produces it. The owner's complaint was that clicking did not
 * go anywhere — so this component's contract is that **every record either has children or says
 * why it has none** (`leafReason`), and a record with neither is treated as a bug by the tests.
 *
 * Density is deliberate: monospace values, tabular rows, 11–12 px type, no paragraphs. Prose is
 * metadata here (a subtitle, a `leafReason`), never the body.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ChevronRight, ChevronLeft, CircleSlash, ExternalLink } from 'lucide-react';
import { ascend, current, descend, gapsIn, hasDeeper, measure, pathKey, resolvePath, trail, type DrillField, type DrillNode } from './drill';

export interface DrilldownInspectorProps {
  readonly root: DrillNode;
  /** Called whenever the path changes, for URL sync or for a parent that needs the record. */
  readonly onPathChange?: (path: readonly DrillNode[]) => void;
  /** The path to open on mount (from the URL). Resolved by the caller. */
  readonly initialPath?: readonly DrillNode[];
  /** Height of the level list, to line up with the scene beside it. */
  readonly height?: number;
  /**
   * A record to open *after mount*. `initialPath` is a seed; this is a control. The scene beside
   * the inspector selects a node, and a selected node that does not open its record is a dead
   * control — so the parent hands the resolved path back here and the inspector follows it.
   */
  readonly focusPath?: readonly DrillNode[];
}

const toneInk: Record<NonNullable<DrillField['tone']>, string> = {
  ok: 'var(--ok)',
  warn: 'var(--warn)',
  bad: 'var(--loss)',
  muted: 'var(--text-faint)',
};

/** A field value: `null` is an em dash with the reason kept reachable, never a zero. */
const render = (field: DrillField): string => {
  if (field.value === null || field.value === undefined) return '—';
  if (typeof field.value === 'boolean') return field.value ? 'yes' : 'no';
  return String(field.value);
};

export const DrilldownInspector: React.FC<DrilldownInspectorProps> = ({
  root,
  onPathChange,
  initialPath,
  height = 420,
  focusPath,
}) => {
  const [path, setPath] = useState<readonly DrillNode[]>(initialPath?.length ? initialPath : [root]);
  const [loaded, setLoaded] = useState<Record<string, readonly DrillNode[]>>({});
  const [busy, setBusy] = useState<string | null>(null);
  // Below 560px the two-column shape clips its own values — a 330px ticket column showed "b"
  // where "buy" should be. Stack instead of squeezing: the level list above, the record below,
  // both full width. Measured, not guessed from a media query, because the panel's width here
  // comes from the column it was dropped into, not from the viewport.
  const hostRef = useRef<HTMLDivElement | null>(null);
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const el = hostRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width ?? el.clientWidth;
      setNarrow(width < 560);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // A rebuilt tree must not restore stale nodes — and must not throw the reader back to the root
  // either. Both happened: the first position stored nodes, so a rebuilt tree restored copies whose
  // children no longer existed; the first fix reset on every root identity, so a page that polls
  // every few seconds reset the panel under the reader's hands (seen in the ticket's inline record,
  // which returned to L1 mid-walk).
  //
  // The rule now: re-walk the CURRENT ids through the NEW tree. If the path still resolves, keep the
  // place and swap in the fresh node objects; if it does not, fall back to the seed or the root.
  // `initialPath` is the mount seed only — the parent echoes it back on every navigation, and
  // re-seeding on each echo would undo the click that just happened.
  const seeded = useRef(false);
  useEffect(() => {
    const seed = !seeded.current && initialPath?.length ? resolvePath(root, pathKey(initialPath)) : null;
    if (seed) seeded.current = true;
    setPath((current) => seed ?? resolvePath(root, pathKey(current)) ?? [root]);
    setLoaded({});
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initialPath is the mount seed
  }, [root]);

  // Follow an explicit focus request from the scene. Keyed by the path's own identity so a parent
  // echo of the path the reader is already on does not re-seat it (that echo fires every
  // navigation), and so a poll that rebuilds the tree does not yank the reader mid-walk.
  const focused = useRef<string | null>(null);
  useEffect(() => {
    if (!focusPath?.length) return;
    const key = pathKey(focusPath);
    if (focused.current === key) return;
    focused.current = key;
    const next = resolvePath(root, key);
    if (next) setPath(next);
  }, [root, focusPath]);

  useEffect(() => { onPathChange?.(path); }, [path, onPathChange]);

  const node = current(path) ?? root;
  const crumbs = trail(path);
  const gaps = gapsIn(path);
  const size = useMemo(() => measure(root), [root]);
  const children = loaded[node.id] ?? node.children ?? [];
  const parent = path.length > 1 ? path[path.length - 2] : null;
  // Only records of the same kind: a limit offers its fellow limits, not every decision at the
  // level, which turned a navigation aid into a wall of chips.
  const siblings = (parent ? (loaded[parent.id] ?? parent.children ?? []) : []).filter(
    (candidate) => candidate.kind === node.kind,
  );

  const expand = useCallback(async (child: DrillNode) => {
    setPath((p) => descend(p, child));
    if (!child.children?.length && child.loadChildren) {
      setBusy(child.id);
      try {
        setLoaded((cache) => ({ ...cache, [child.id]: [] }));
        const rows = await child.loadChildren?.();
        setLoaded((cache) => ({ ...cache, [child.id]: rows ?? [] }));
      } finally {
        setBusy(null);
      }
    }
  }, []);

  const goUp = () => setPath((p) => ascend(p, 1));

  return (
    <div
      ref={hostRef}
      data-layout={narrow ? 'stacked' : 'split'}
      style={{
        display: 'grid',
        gridTemplateColumns: narrow ? 'minmax(0, 1fr)' : 'minmax(190px, 0.72fr) minmax(320px, 1.28fr)',
        gridTemplateRows: narrow ? 'auto minmax(0, 1fr)' : undefined,
        gap: 0,
        border: '1px solid var(--border)',
        borderRadius: 'var(--r-md)',
        overflow: 'hidden',
        background: 'var(--surface)',
        height,
      }}
    >
      {/* ── level list ─────────────────────────────────────────────────────── */}
      <div
        style={
          narrow
            ? { order: 2, borderTop: '1px solid var(--border)', overflowY: 'auto', maxHeight: 132 }
            : { borderRight: '1px solid var(--border)', overflowY: 'auto', height }
        }
      >
        <div style={{ ...headerRow, display: narrow ? 'none' : 'flex' }}>
          <span style={{ fontSize: 'var(--fs-label)', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase' }}>records</span>
          <span style={{ fontVariantNumeric: 'tabular-nums' }}>{size.records}</span>
        </div>
        {children.length === 0 ? (
          <div style={{ padding: '10px 12px' }}>
            <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.06em', fontWeight: 800 }}>
              floor
            </div>
            <div style={{ marginTop: 5, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6 }}>
              {busy === node.id ? 'loading…' : node.leafReason ?? 'This record has no deeper records.'}
            </div>
            {/* The panel must still offer a way onward: up, or back to a sibling list. */}
            {path.length > 1 && (
              <button type="button" onClick={goUp} style={{ ...tinyButton, marginTop: 8 }}>
                <ChevronLeft size={10} aria-hidden style={{ marginRight: 3 }} /> back to {path[path.length - 2]?.title ?? 'parent'}
              </button>
            )}
          </div>
        ) : (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {children.map((child) => (
              <li key={child.id}>
                <button
                  type="button"
                  onClick={() => void expand(child)}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '10px 1fr auto',
                    alignItems: 'center',
                    gap: 6,
                    width: '100%',
                    padding: '7px 12px',
                    background: 'transparent',
                    border: 'none',
                    borderBottom: '1px solid var(--hairline)',
                    color: 'var(--text)',
                    fontSize: 'var(--fs-body)',
                    textAlign: 'left',
                    cursor: 'pointer',
                  }}
                  title={child.subtitle}
                >
                  <ChevronRight size={10} aria-hidden style={{ color: 'var(--text-faint)' }} />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 'var(--fs-body)' }}>{child.title}</span>
                  <span style={{ fontSize: 'var(--fs-label)', color: child.measured === false ? 'var(--text-faint)' : 'var(--text-dim)', fontVariantNumeric: 'tabular-nums' }}>
                    {child.measured === false ? 'declared' : child.fields?.length ? `${child.fields.length}f` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* ── the record ─────────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', flexDirection: 'column', minWidth: 0, height: narrow ? undefined : height, order: narrow ? 1 : undefined, minHeight: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 12px', borderBottom: '1px solid var(--border)' }}>
          <button
            type="button"
            onClick={goUp}
            disabled={path.length <= 1}
            aria-label="Up one level"
            style={{ ...tinyButton, flexShrink: 0, opacity: path.length <= 1 ? 0.4 : 1 }}
          >
            <ChevronLeft size={14} aria-hidden />
          </button>
          {/* One line, never wrapped. Ancestors shrink and ellipsize; the record being read and the
              level badge keep their space, because a breadcrumb you cannot finish is not one. */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 3, minWidth: 0, flex: 1, overflow: 'hidden', whiteSpace: 'nowrap' }}>
            {(narrow ? crumbs.slice(-1) : crumbs).map(({ node: crumb, index }, position) => {
              const last = index === crumbs.length - 1;
              return (
                <React.Fragment key={`${crumb.id}-${index}`}>
                  {position > 0 && !narrow && <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)', flexShrink: 0 }}>/</span>}
                  <button
                    type="button"
                    onClick={() => { if (!last) setPath(path.slice(0, index + 1)); }}
                    // The record being read is a current location, not a door to
                    // itself. Saying so also tells a reader (and the census) that
                    // pressing it is not supposed to change anything.
                    aria-current={last ? 'page' : undefined}
                    title={crumb.title}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      padding: 0,
                      color: last ? 'var(--text-strong)' : 'var(--text-faint)',
                      fontSize: 'var(--fs-body)',
                      fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
                      cursor: last ? 'default' : 'pointer',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      flexShrink: last ? 0 : 1,
                      maxWidth: last ? 190 : 120,
                    }}
                  >
                    {crumb.title}
                  </button>
                </React.Fragment>
              );
            })}
          </div>
          <span
            style={{
              flexShrink: 0,
              fontSize: 'var(--fs-body)',
              fontWeight: 700,
              color: 'var(--text-dim)',
              fontVariantNumeric: 'tabular-nums',
              border: '1px solid var(--border)',
              borderRadius: 999,
              padding: '1px 8px',
            }}
          >
            L{path.length}/{size.depth}
          </span>
        </div>

        <div style={{ padding: '10px 12px 5px' }}>
          <div style={{ fontSize: 'var(--fs-value)', fontWeight: 750, color: 'var(--text-strong)', letterSpacing: '-0.01em', lineHeight: 1.25 }}>{node.title}</div>
          {node.subtitle && (
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 3, lineHeight: 1.45 }}>{node.subtitle}</div>
          )}
        </div>

        <div style={{ flex: 1, overflowY: 'auto', padding: '4px 12px 14px' }}>
          {node.fields?.length ? (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)', tableLayout: 'fixed' }}>
              <tbody>
                {node.fields.map((field) => (
                  <tr key={field.key} style={{ borderTop: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '4px 8px 4px 0', color: 'var(--text-faint)', verticalAlign: 'top', width: '38%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{field.label}</td>
                    <td
                      style={{
                        padding: '4px 0',
                        textAlign: field.mono ? 'right' : 'left',
                        fontFamily: field.mono ? 'ui-monospace, SFMono-Regular, Menlo, monospace' : undefined,
                        color: field.tone ? toneInk[field.tone] : field.value === null ? 'var(--text-faint)' : 'var(--text)',
                        fontVariantNumeric: 'tabular-nums',
                        wordBreak: 'break-word',
                      }}
                      title={field.source ? `Source: ${field.source}` : undefined}
                    >
                      {render(field)}
                      {field.source && (
                        // A glyph the fonts in this app actually have. `ⓘ` rendered as a tofu box.
                        <span
                          aria-hidden
                          style={{
                            display: 'inline-grid',
                            placeItems: 'center',
                            width: 13,
                            height: 13,
                            marginLeft: 5,
                            borderRadius: 999,
                            border: '1px solid var(--border)',
                            color: 'var(--text-faint)',
                            fontSize: 'var(--fs-micro)',
                            fontWeight: 800,
                            verticalAlign: 'middle',
                          }}
                        >
                          i
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', paddingTop: 6 }}>
              <span style={{ fontSize: 'var(--fs-body)', lineHeight: 1.6 }}>{node.leafReason ?? 'No fields were returned for this record.'}</span>
            </div>
          )}

          {siblings.length > 1 && (
            <div style={{ marginTop: 12, borderTop: '1px solid var(--hairline)', paddingTop: 8 }}>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 5 }}>
                in this level
              </div>
              <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                {siblings.map((sibling) => {
                  const here = sibling.id === node.id;
                  return (
                    <button
                      key={sibling.id}
                      type="button"
                      onClick={() => {
                        if (!here) setPath([...path.slice(0, -1), sibling]);
                      }}
                      aria-current={here ? 'true' : undefined}
                      title={sibling.subtitle}
                      style={{
                        border: `1px solid ${here ? 'var(--accent)' : 'var(--border)'}`,
                        background: here ? 'var(--accent-soft, var(--surface))' : 'transparent',
                        color: here ? 'var(--text-strong)' : 'var(--text-dim)',
                        borderRadius: 999,
                        padding: '2px 9px',
                        fontSize: 'var(--fs-label)',
                        fontWeight: here ? 800 : 600,
                        cursor: here ? 'default' : 'pointer',
                        maxWidth: 190,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {sibling.title}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {gaps.length > 0 && (
            <div style={{ marginTop: 10, border: '1px solid var(--border)', borderRadius: 6, padding: '6px 9px' }}>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--warn)', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                unmeasured · {gaps.length}
              </div>
              {gaps.slice(0, 6).map((g) => (
                <div key={`${g.key}-${g.level}`} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 3, lineHeight: 1.45 }}>
                  {g.label}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* ── actions ──────────────────────────────────────────────────────── */}
        {node.actions?.length ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, padding: '6px 10px', borderTop: '1px solid var(--border)' }}>
            {node.actions.filter((a) => !a.destructive).map((a) => (
              <button key={a.id} type="button" disabled={Boolean(a.disabledReason)} title={a.disabledReason} onClick={() => void a.run()} style={tinyButton}>
                {a.label}
                <ExternalLink size={9} aria-hidden style={{ marginLeft: 4 }} />
              </button>
            ))}
            {node.actions.filter((a) => a.destructive).map((a) => (
              <button
                key={a.id}
                type="button"
                disabled={Boolean(a.disabledReason)}
                title={a.disabledReason}
                onClick={() => { if (window.confirm(`${a.label} — this cannot be undone. Continue?`)) void a.run(); }}
                style={{ ...tinyButton, borderColor: 'var(--loss)', color: 'var(--loss)', marginLeft: 'auto' }}
              >
                {a.label}
              </button>
            ))}
          </div>
        ) : null}

        {!hasDeeper(node) && !node.fields?.length && (
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '5px 10px', borderTop: '1px solid var(--border)', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
            <CircleSlash size={10} aria-hidden /> end of this record
          </div>
        )}
      </div>
    </div>
  );
};

const headerRow: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  padding: '6px 10px',
  borderBottom: '1px solid var(--border)',
  fontSize: 'var(--fs-micro)',
  fontWeight: 800,
  letterSpacing: '0.05em',
  textTransform: 'uppercase',
  color: 'var(--text-faint)',
  position: 'sticky',
  top: 0,
  background: 'var(--surface)',
  zIndex: 1,
};

const tinyButton: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  minHeight: 22,
  padding: '2px 7px',
  background: 'var(--raised)',
  border: '1px solid var(--border)',
  borderRadius: 4,
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-micro)',
  cursor: 'pointer',
};

export default DrilldownInspector;
