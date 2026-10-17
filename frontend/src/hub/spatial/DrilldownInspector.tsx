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
import React, { useCallback, useEffect, useMemo, useState } from 'react';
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
}) => {
  const [path, setPath] = useState<readonly DrillNode[]>(initialPath?.length ? initialPath : [root]);
  const [loaded, setLoaded] = useState<Record<string, readonly DrillNode[]>>({});
  const [busy, setBusy] = useState<string | null>(null);

  // A new root means a new record family — reset rather than showing a stranger's fields.
  // Keyed on the root only: `initialPath` is echoed back by the parent on every navigation, and
  // resetting the loaded-children cache on each echo would refetch a level the reader just opened.
  useEffect(() => {
    // Seed from `initialPath` only when every id in it still resolves against THIS tree. After the
    // tree is rebuilt (the capability matrix arriving after the directory), a seed from the previous
    // tree would restore nodes whose children no longer exist — an agent that shows no capabilities
    // even though the registry now returns them. Ids alone are not enough: the ids match, the shape
    // does not, so the seed is re-walked and rejected unless it reaches the same place.
    // Resolve to THIS tree's own node objects. The ids may match while the shape does not, and a
    // restored node keeps whatever children it was built with — so the seed is re-walked and the
    // fresh records are what gets stored, never the caller's copies.
    const usable = (initialPath?.length && resolvePath(root, pathKey(initialPath))) || [root];
    setPath(usable);
    setLoaded({});
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initialPath is the mount seed
  }, [root]);

  useEffect(() => { onPathChange?.(path); }, [path, onPathChange]);

  const node = current(path) ?? root;
  const crumbs = trail(path);
  const gaps = gapsIn(path);
  const size = useMemo(() => measure(root), [root]);
  const children = loaded[node.id] ?? node.children ?? [];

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
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(180px, 0.9fr) minmax(260px, 1.1fr)', gap: 0, border: '1px solid var(--border)', borderRadius: 'var(--r-md)', overflow: 'hidden', background: 'var(--surface)', height }}>
      {/* ── level list ─────────────────────────────────────────────────────── */}
      <div style={{ borderRight: '1px solid var(--border)', overflowY: 'auto', height }}>
        <div style={headerRow}>
          <span>records</span>
          <span style={{ fontVariantNumeric: 'tabular-nums' }}>{size.records}</span>
        </div>
        {children.length === 0 ? (
          <div style={{ padding: '8px 10px' }}>
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>
              floor
            </div>
            <div style={{ marginTop: 4, color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', lineHeight: 1.55 }}>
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
                    padding: '5px 10px',
                    background: 'transparent',
                    border: 'none',
                    borderBottom: '1px solid var(--hairline)',
                    color: 'var(--text)',
                    fontSize: 'var(--fs-label)',
                    textAlign: 'left',
                    cursor: 'pointer',
                  }}
                  title={child.subtitle}
                >
                  <ChevronRight size={10} aria-hidden style={{ color: 'var(--text-faint)' }} />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{child.title}</span>
                  <span style={{ fontSize: 'var(--fs-micro)', color: child.measured === false ? 'var(--text-faint)' : 'var(--text-dim)', fontVariantNumeric: 'tabular-nums' }}>
                    {child.measured === false ? 'declared' : child.fields?.length ? `${child.fields.length}f` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* ── the record ─────────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', flexDirection: 'column', minWidth: 0, height }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', borderBottom: '1px solid var(--border)', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={goUp}
            disabled={path.length <= 1}
            aria-label="Up one level"
            style={{ ...tinyButton, opacity: path.length <= 1 ? 0.4 : 1 }}
          >
            <ChevronLeft size={12} aria-hidden />
          </button>
          {crumbs.map(({ node: crumb, index }) => (
            <React.Fragment key={`${crumb.id}-${index}`}>
              {index > 0 && <span style={{ color: 'var(--text-faint)', fontSize: 10 }}>/</span>}
              <button
                type="button"
                onClick={() => setPath(path.slice(0, index + 1))}
                style={{
                  background: 'transparent',
                  border: 'none',
                  padding: 0,
                  color: index === crumbs.length - 1 ? 'var(--text-strong)' : 'var(--text-faint)',
                  fontSize: 'var(--fs-micro)',
                  fontFamily: 'ui-monospace, monospace',
                  cursor: index === crumbs.length - 1 ? 'default' : 'pointer',
                }}
              >
                {crumb.title}
              </button>
            </React.Fragment>
          ))}
          <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', fontVariantNumeric: 'tabular-nums' }}>
            L{path.length}/{size.depth}
          </span>
        </div>

        <div style={{ padding: '8px 10px 4px' }}>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', letterSpacing: '-0.01em' }}>{node.title}</div>
          {node.subtitle && (
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-dim)', marginTop: 2 }}>{node.subtitle}</div>
          )}
        </div>

        <div style={{ flex: 1, overflowY: 'auto', padding: '4px 10px 8px' }}>
          {node.fields?.length ? (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-micro)' }}>
              <tbody>
                {node.fields.map((field) => (
                  <tr key={field.key} style={{ borderTop: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '3px 6px 3px 0', color: 'var(--text-faint)', whiteSpace: 'nowrap', verticalAlign: 'top' }}>{field.label}</td>
                    <td
                      style={{
                        padding: '3px 0',
                        textAlign: field.mono ? 'right' : 'left',
                        fontFamily: field.mono ? 'ui-monospace, SFMono-Regular, Menlo, monospace' : undefined,
                        color: field.tone ? toneInk[field.tone] : field.value === null ? 'var(--text-faint)' : 'var(--text)',
                        fontVariantNumeric: 'tabular-nums',
                        wordBreak: 'break-word',
                      }}
                      title={field.source ? `Source: ${field.source}` : undefined}
                    >
                      {render(field)}
                      {field.source && <span style={{ color: 'var(--text-faint)', marginLeft: 4 }}>ⓘ</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', paddingTop: 6 }}>
              {node.leafReason ?? 'No fields were returned for this record.'}
            </div>
          )}

          {gaps.length > 0 && (
            <div style={{ marginTop: 8, border: '1px solid var(--border)', borderRadius: 4, padding: '5px 7px' }}>
              <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--warn)', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                unmeasured · {gaps.length}
              </div>
              {gaps.slice(0, 6).map((g) => (
                <div key={`${g.key}-${g.level}`} style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-dim)', marginTop: 2 }}>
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
