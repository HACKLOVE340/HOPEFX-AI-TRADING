import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { GridLayout, useContainerWidth, type Layout } from 'react-grid-layout';
import 'react-grid-layout/css/styles.css';
import { aiCoreApi } from '../../hooks/useApi';
import { useStore } from '../../store';

/*
 * AI Core widget workspace (production build of the approved flow prototype,
 * docs/design/ai-core-widget-workspace-flow-prototype.html, approved 2026-10-23).
 *
 * Read-only widgets, one deployment-wide saved layout. Drag and resize are
 * conveniences; every move, resize, add, and remove also has a keyboard button,
 * because the grid is a pointer affordance and must not be the only way in.
 * Nothing changes the saved layout until "Save layout" succeeds. A save the
 * server refuses is reported as not saved, and the edits stay on the page.
 */

type WidgetId = 'council' | 'directory' | 'risk' | 'incidents' | 'notify' | 'mcp' | 'review' | 'budget';
type Span = 3 | 4 | 6 | 12;
type Source = 'council' | 'capabilities' | 'defensive' | 'review' | 'budget' | null;

const SPANS: Span[] = [3, 4, 6, 12];
const MAX_WIDGETS = 5;
const NARROW_BELOW_PX = 768;
const ROW_HEIGHT = 120;

export const WIDGET_CATALOGUE: ReadonlyArray<{ id: WidgetId; title: string; defaultSpan: Span; source: Source; noSourceNote?: string }> = [
  { id: 'council', title: 'Department council', defaultSpan: 12, source: 'council' },
  { id: 'directory', title: 'Department directory', defaultSpan: 6, source: 'capabilities' },
  { id: 'risk', title: 'Risk status', defaultSpan: 6, source: 'defensive' },
  { id: 'incidents', title: 'Recent incidents', defaultSpan: 4, source: null, noSourceNote: 'No live incident source is connected yet.' },
  { id: 'notify', title: 'Notification policy', defaultSpan: 4, source: null, noSourceNote: 'No live notification-policy source is connected yet.' },
  { id: 'mcp', title: 'MCP tools (read-only)', defaultSpan: 4, source: null, noSourceNote: 'No live MCP listing endpoint is connected yet.' },
  { id: 'review', title: 'Review queue', defaultSpan: 4, source: 'review' },
  { id: 'budget', title: 'Budget', defaultSpan: 4, source: 'budget' },
];

const BY_ID = new Map(WIDGET_CATALOGUE.map((w) => [w.id, w]));
const DEFAULT_LAYOUT: WidgetId[] = ['council', 'risk', 'directory'];

const button: React.CSSProperties = { minHeight: 36, border: '1px solid var(--border)', borderRadius: 8, background: 'var(--raised)', color: 'var(--text-strong)', padding: '0 10px', fontWeight: 700, cursor: 'pointer' };
const primary: React.CSSProperties = { ...button, borderColor: 'var(--accent)', background: 'var(--accent-soft)' };
const card: React.CSSProperties = { border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--pad-card)', background: 'color-mix(in srgb, var(--surface) 88%, transparent)', height: '100%', boxSizing: 'border-box', overflow: 'hidden' };
const label: React.CSSProperties = { color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: 'var(--tracking-label)', textTransform: 'uppercase' };
const notice = (tone: 'ok' | 'warn' | 'bad' | 'info'): React.CSSProperties => ({
  borderLeft: `3px solid ${tone === 'ok' ? 'var(--ok)' : tone === 'warn' ? 'var(--warn)' : tone === 'bad' ? 'var(--loss)' : 'var(--accent)'}`,
  padding: '8px 10px',
  margin: '8px 0',
  borderRadius: 6,
  background: 'var(--raised)',
  color: 'var(--text-strong)',
  fontSize: 'var(--fs-body)',
});

export function sameOrder(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

export function snapSpan(width: number): Span {
  const found = SPANS.find((span) => span >= width);
  return found ?? 12;
}

/** Pack widgets left to right, wrapping at 12 columns. Used for the grid's positions. */
export function packPositions(order: readonly WidgetId[], spans: Record<string, number>): Array<{ i: string; x: number; y: number; w: number; h: number }> {
  let x = 0;
  let y = 0;
  let rowHeight = 0;
  return order.map((id) => {
    const w = spans[id] ?? BY_ID.get(id)?.defaultSpan ?? 4;
    if (x + w > 12) {
      x = 0;
      y += rowHeight;
      rowHeight = 0;
    }
    const position = { i: id, x, y, w, h: 3 };
    x += w;
    rowHeight = Math.max(rowHeight, 3);
    return position;
  });
}

function errorStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } } | null)?.response?.status;
}

function errorDetail(error: unknown): string {
  return (error as { response?: { data?: { detail?: string } } } | null)?.response?.data?.detail ?? '';
}

type LayoutPayload = { layout: string[]; source: string; note: string | null; sizes: Record<string, number>; default: string[]; catalogue: string[]; max_widgets: number };

function WidgetBody({ widget, narrow }: { widget: (typeof WIDGET_CATALOGUE)[number]; narrow: boolean }) {
  const query = useQuery({
    queryKey: ['ai-core', 'widget-source', widget.source],
    queryFn: async () => {
      switch (widget.source) {
        case 'council':
          return (await aiCoreApi.council()).data;
        case 'capabilities':
          return (await aiCoreApi.capabilities()).data;
        case 'defensive':
          return (await aiCoreApi.defensiveIntelligence()).data;
        case 'review':
          return (await aiCoreApi.reviewTasks()).data;
        case 'budget':
          return (await aiCoreApi.budget()).data;
        default:
          return null;
      }
    },
    enabled: widget.source !== null,
    retry: false,
  });

  if (widget.source === null) {
    return <p style={{ margin: 0, color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>{widget.noSourceNote} Shown as unknown, not zero.</p>;
  }
  if (query.isLoading) {
    return <p style={{ margin: 0, color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }} role="status">Loading live reading…</p>;
  }
  if (query.isError) {
    return <p style={{ margin: 0, color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>Unavailable: the source did not respond. Unknown, not zero.</p>;
  }
  const data = query.data as Record<string, unknown> | null | undefined;
  let summary = 'Live response received. Open the matching tab for detail.';
  if (widget.source === 'defensive' && data) {
    const unmeasured = Array.isArray(data.unmeasured) ? data.unmeasured.length : null;
    summary = `Status: ${String(data.status ?? 'unknown')}. Unmeasured values: ${unmeasured ?? 'unknown'}.`;
  }
  if (widget.source === 'review' && data && Array.isArray(data.tasks)) {
    const tasks = data.tasks as Array<{ status?: string }>;
    const open = tasks.filter((task) => task.status === 'open').length;
    summary = `${tasks.length} review task(s), ${open} open.`;
  }
  return <p style={{ margin: 0, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', display: narrow ? 'block' : undefined }}>{summary}</p>;
}

export const WidgetWorkspace: React.FC = () => {
  const queryClient = useQueryClient();
  const role = useStore((state) => state.user?.role ?? '');
  const canEdit = role === 'superadmin';
  const { width, containerRef, mounted } = useContainerWidth({ measureBeforeMount: true });
  const narrow = mounted && width < NARROW_BELOW_PX;
  const reducedMotion = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

  const layoutQuery = useQuery<LayoutPayload>({
    queryKey: ['ai-core', 'widget-layout'],
    queryFn: async () => (await aiCoreApi.widgetLayout()).data,
    retry: false,
    refetchOnWindowFocus: false,
  });

  const [order, setOrder] = useState<WidgetId[]>(DEFAULT_LAYOUT);
  const [spans, setSpans] = useState<Record<string, number>>(() => Object.fromEntries(DEFAULT_LAYOUT.map((id) => [id, BY_ID.get(id)!.defaultSpan])));
  const [saved, setSaved] = useState<{ order: WidgetId[]; spans: Record<string, number> } | null>(null);
  const [fallback, setFallback] = useState(false);
  const [picker, setPicker] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState<WidgetId | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [notice_, setNotice] = useState<{ tone: 'ok' | 'warn' | 'bad' | 'info'; text: string } | null>(null);
  const [expired, setExpired] = useState(false);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [announce, setAnnounce] = useState('');
  const addButton = useRef<HTMLButtonElement | null>(null);
  // Set when the picker closes by a user action; the effect below returns focus to the Add button.
  const returnFocus = useRef(false);
  const dirtyDraft = saved !== null && (!sameOrder(order, saved.order) || JSON.stringify(spans) !== JSON.stringify(saved.spans));

  // Load the saved layout into the draft, unless the user has already changed it.
  // Load the server layout. A draft with unsaved changes is never overwritten by a refetch.
  useEffect(() => {
    if (!layoutQuery.data) return;
    const data = layoutQuery.data;
    const next = data.layout.filter((id): id is WidgetId => BY_ID.has(id as WidgetId)) as WidgetId[];
    const nextSpans = { ...data.sizes };
    setSaved({ order: next, spans: nextSpans });
    if (!dirtyDraft) {
      setOrder(next);
      setSpans(nextSpans);
    }
    setFallback(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layoutQuery.data]);

  useEffect(() => {
    if (!picker && returnFocus.current) {
      returnFocus.current = false;
      addButton.current?.focus();
    }
  }, [picker]);

  useEffect(() => {
    if (!focusId) return;
    const node = document.querySelector<HTMLElement>(`[data-widget-id="${focusId}"] h3`);
    node?.focus?.();
    setFocusId(null);
  }, [focusId, order]);

  const dirty = dirtyDraft;
  const ready = layoutQuery.isSuccess || fallback;
  const unreachable = layoutQuery.isError && !fallback;
  const canSave = canEdit && layoutQuery.isSuccess && !fallback;

  const save = useMutation({
    mutationFn: async () => {
      const sizes: Record<string, number> = {};
      order.forEach((id) => {
        sizes[id] = spans[id] ?? BY_ID.get(id)!.defaultSpan;
      });
      return (await aiCoreApi.saveWidgetLayout({ layout: order, sizes })).data;
    },
    onSuccess: (data: { layout: string[]; sizes: Record<string, number> }) => {
      setSaved({ order: data.layout as WidgetId[], spans: data.sizes });
      setExpired(false);
      setNotice({ tone: 'ok', text: 'Layout saved.' });
      setAnnounce('Layout saved');
      void queryClient.invalidateQueries({ queryKey: ['ai-core', 'widget-layout'] });
    },
    onError: (error: unknown) => {
      if (errorStatus(error) === 401) {
        setExpired(true);
      } else {
        const detail = errorDetail(error);
        setNotice({ tone: 'bad', text: detail || 'Save failed: the layout service returned an error. Your edits are still on this page. Retry or cancel.' });
      }
      setAnnounce('Save failed. Retry or cancel.');
    },
  });

  function revert() {
    if (!saved) return;
    setOrder(saved.order);
    setSpans(saved.spans);
    setNotice({ tone: 'info', text: 'Changes discarded. The saved layout is shown.' });
    setAnnounce('Changes discarded');
  }

  function add(id: WidgetId) {
    if (order.includes(id)) return setNotice({ tone: 'warn', text: 'That widget is already on the grid.' });
    if (order.length >= MAX_WIDGETS) return setNotice({ tone: 'warn', text: `The grid holds at most ${MAX_WIDGETS} widgets. Remove one first.` });
    setOrder([...order, id]);
    setSpans({ ...spans, [id]: BY_ID.get(id)!.defaultSpan });
    setPicker(false);
    setFocusId(id);
    setNotice({ tone: 'info', text: `Added ${BY_ID.get(id)!.title}. Not saved yet.` });
    setAnnounce(`Added ${BY_ID.get(id)!.title}`);
    returnFocus.current = true;
  }

  function move(id: WidgetId, delta: -1 | 1) {
    const index = order.indexOf(id);
    const target = index + delta;
    if (index < 0 || target < 0 || target >= order.length) return setNotice({ tone: 'info', text: 'Already at the edge.' });
    const next: WidgetId[] = [...order];
    const moved = next[index] as WidgetId;
    next[index] = next[target] as WidgetId;
    next[target] = moved;
    setOrder(next);
    setFocusId(id);
    setAnnounce(`${BY_ID.get(id)!.title} moved to position ${target + 1}`);
  }

  function resize(id: WidgetId, delta: -1 | 1) {
    const current = spans[id] ?? BY_ID.get(id)!.defaultSpan;
    const index = SPANS.indexOf(current as Span);
    const nextIndex = Math.max(0, Math.min(SPANS.length - 1, index + delta));
    const nextSpan: Span = SPANS[nextIndex] ?? (current as Span);
    setSpans({ ...spans, [id]: nextSpan });
    setFocusId(id);
    setAnnounce(`${BY_ID.get(id)!.title} is now ${nextSpan} of 12 columns`);
  }

  function remove(id: WidgetId) {
    setOrder(order.filter((item) => item !== id));
    setConfirmRemove(null);
    setNotice({ tone: 'info', text: `Removed ${BY_ID.get(id)!.title}. Not saved yet.` });
    setAnnounce(`Removed ${BY_ID.get(id)!.title}`);
  }

  function showDefault() {
    setFallback(true);
    setOrder([...DEFAULT_LAYOUT]);
    setSpans(Object.fromEntries(DEFAULT_LAYOUT.map((id) => [id, BY_ID.get(id)!.defaultSpan])));
    setNotice({ tone: 'warn', text: 'Showing the default layout. The saved layout could not be read, so saving is off until the service responds.' });
  }

  const gridLayout: Layout = useMemo(
    () => packPositions(order, spans).map((item) => ({ ...item, w: narrow ? 12 : item.w, minW: 3, minH: 2, static: !canEdit || narrow })),
    [order, spans, narrow, canEdit],
  );

  function onLayoutChange(next: Layout) {
    if (!canEdit || narrow) return;
    const sorted = [...next].sort((a, b) => a.y - b.y || a.x - b.x);
    const nextOrder = sorted.map((item) => item.i as WidgetId);
    const nextSpans: Record<string, number> = { ...spans };
    sorted.forEach((item) => {
      nextSpans[item.i] = snapSpan(item.w);
    });
    if (!sameOrder(nextOrder, order)) setOrder(nextOrder);
    if (JSON.stringify(nextSpans) !== JSON.stringify(spans)) setSpans(nextSpans);
  }

  const available = WIDGET_CATALOGUE.filter((w) => !order.includes(w.id));

  return (
    <div data-testid="widget-workspace" style={{ display: 'grid', gap: 'var(--space-10)' }} className={reducedMotion ? 'wsw-reduced' : undefined}>
      <style>{'.wsw-reduced .react-grid-item { transition: none !important; }'}</style>

      <div role="status" aria-live="polite" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)', whiteSpace: 'nowrap' }}>
        {announce}
      </div>

      <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap', alignItems: 'center' }}>
        <button ref={addButton} type="button" style={button} onClick={() => setPicker((open) => !open)} disabled={!ready || fallback} aria-expanded={picker} aria-controls="wsw-picker">
          Add widget
        </button>
        <button type="button" style={primary} onClick={() => save.mutate()} disabled={!canSave || save.isPending || !dirty} title={!canEdit ? 'Only a superadmin can save the layout.' : undefined}>
          {save.isPending ? 'Saving…' : 'Save layout'}
        </button>
        <button type="button" style={button} onClick={() => setConfirmReset(true)} disabled={!canSave} title={!canEdit ? 'Only a superadmin can reset the layout.' : undefined}>
          Reset to default
        </button>
        <button type="button" style={button} onClick={revert} disabled={!dirty}>
          Discard changes
        </button>
        <span style={{ ...label, marginLeft: 'auto' }}>{order.length} / {MAX_WIDGETS} widgets</span>
      </div>

      {!canEdit && <div style={notice('info')}>You can read the layout. Save and reset need a superadmin.</div>}
      {expired && <div style={notice('bad')}>Your session expired. Your edits are kept on this page. Sign in again to save.</div>}
      {dirty && !expired && <div style={notice('warn')}>Unsaved changes. Save layout to keep them.</div>}
      {notice_ && <div style={notice(notice_.tone)} role={notice_.tone === 'bad' ? 'alert' : undefined}>{notice_.text}</div>}
      {layoutQuery.data?.note && layoutQuery.data.source !== 'saved' && <div style={notice('info')}>{layoutQuery.data.note}</div>}

      {unreachable && (
        <div style={notice('bad')} role="alert">
          The layout service is unreachable. Unknown, not zero.{' '}
          <button type="button" style={button} onClick={() => void layoutQuery.refetch()}>Retry</button>{' '}
          <button type="button" style={button} onClick={showDefault}>Show default layout</button>
        </div>
      )}
      {layoutQuery.isLoading && <div role="status" style={{ ...card, color: 'var(--text-dim)' }}>Loading the saved layout…</div>}

      {picker && (
        <div id="wsw-picker" role="dialog" aria-label="Add a widget" style={{ ...card, display: 'grid', gap: 'var(--space-6)' }} onKeyDown={(event) => {
          if (event.key === 'Escape') {
            event.stopPropagation();
            setPicker(false);
            returnFocus.current = true;
          }
        }}>
          <div style={label}>Add a widget</div>
          {available.length === 0 && <p style={{ margin: 0, color: 'var(--text-dim)' }}>Every widget is already on the grid.</p>}
          {available.map((w) => (
            <button key={w.id} type="button" style={{ ...button, justifyContent: 'flex-start' }} onClick={() => add(w.id)}>
              {w.title}{w.source === null ? ' (no live source yet)' : ''}
            </button>
          ))}
          <button type="button" style={button} onClick={() => { setPicker(false); returnFocus.current = true; }}>Close</button>
        </div>
      )}

      {ready && !unreachable && order.length === 0 && (
        <div style={{ ...card, color: 'var(--text-dim)' }}>No widgets yet. Add one to start.</div>
      )}

      {ready && order.length > 0 && (
        <div ref={containerRef as React.RefObject<HTMLDivElement>} style={{ width: '100%' }}>
          {mounted && (
            <GridLayout
              width={width}
              layout={gridLayout}
              gridConfig={{ cols: 12, rowHeight: ROW_HEIGHT, margin: [10, 10] }}
              dragConfig={{ enabled: canEdit && !narrow, handle: '.wsw-drag-handle' }}
              resizeConfig={{ enabled: canEdit && !narrow }}
              onLayoutChange={onLayoutChange}
            >
              {order.map((id) => {
                const widget = BY_ID.get(id)!;
                const span = spans[id] ?? widget.defaultSpan;
                return (
                  <div key={id} data-widget-id={id} data-span={span} style={{ ...card }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 'var(--space-6)', marginBottom: 'var(--space-6)' }}>
                      <h3 tabIndex={-1} style={{ margin: 0, fontSize: 'var(--fs-title)', color: 'var(--text-strong)', outline: 'none' }}>
                        <span className="wsw-drag-handle" aria-hidden style={{ cursor: canEdit && !narrow ? 'grab' : 'default', marginRight: 'var(--space-6)' }}>⠿</span>
                        {widget.title}
                      </h3>
                      <span style={label}>position {order.indexOf(id) + 1} of {order.length}</span>
                    </div>
                    <WidgetBody widget={widget} narrow={narrow} />
                    {canEdit && (
                      <div style={{ display: 'flex', gap: 'var(--space-6)', flexWrap: 'wrap', marginTop: 'var(--space-8)' }}>
                        <button type="button" style={button} onClick={() => move(id, -1)} disabled={order.indexOf(id) === 0} aria-label={`Move ${widget.title} earlier`}>Earlier</button>
                        <button type="button" style={button} onClick={() => move(id, 1)} disabled={order.indexOf(id) === order.length - 1} aria-label={`Move ${widget.title} later`}>Later</button>
                        {!narrow && <button type="button" style={button} onClick={() => resize(id, -1)} disabled={span === 3} aria-label={`Narrow ${widget.title}`}>Narrower</button>}
                        {!narrow && <button type="button" style={button} onClick={() => resize(id, 1)} disabled={span === 12} aria-label={`Widen ${widget.title}`}>Wider</button>}
                        {confirmRemove === id ? (
                          <>
                            <button type="button" style={primary} onClick={() => remove(id)}>Confirm remove {widget.title}</button>
                            <button type="button" style={button} onClick={() => setConfirmRemove(null)}>Cancel</button>
                          </>
                        ) : (
                          <button type="button" style={button} onClick={() => setConfirmRemove(id)} aria-label={`Remove ${widget.title}`}>Remove</button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </GridLayout>
          )}
        </div>
      )}

      {confirmReset && (
        <div role="alertdialog" aria-label="Confirm reset" style={{ ...card, display: 'grid', gap: 'var(--space-8)' }}>
          <p style={{ margin: 0, color: 'var(--text-strong)' }}>Reset to the default layout? This is not saved until you save the layout.</p>
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            <button type="button" style={primary} onClick={() => { setOrder([...DEFAULT_LAYOUT]); setSpans(Object.fromEntries(DEFAULT_LAYOUT.map((id) => [id, BY_ID.get(id)!.defaultSpan]))); setConfirmReset(false); setNotice({ tone: 'info', text: 'Reset to the default layout. Not saved yet.' }); setAnnounce('Reset to default'); }}>Confirm reset</button>
            <button type="button" style={button} onClick={() => setConfirmReset(false)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
};

export default WidgetWorkspace;
