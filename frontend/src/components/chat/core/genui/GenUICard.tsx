/**
 * The frame every ui/1.0 card is drawn in, and the registry of bodies.
 *
 * Only a REGISTERED component renders; anything else, or anything that fails
 * `validateDescriptor`, returns null and the chat shows its text (and the plain
 * lookup summary) instead. A body that throws is caught by the boundary and
 * says so. Every card shows where its figures came from and when.
 */
import React, { useState } from 'react';
import { Link, useInRouterContext } from 'react-router-dom';
import { Copy, ExternalLink, Maximize2, Minimize2, Pin, PinOff } from 'lucide-react';
import { aiAssistantApi } from '../../../../hooks/useApi';
import { ChartPanelBody } from './ChartPanel';
import { DataTableBody, MetricCardBody, ReportViewerBody, StatusPanelBody } from './cards';
import { validateDescriptor, type Metric, type UIDescriptor } from './descriptor';
import { metricText, shortTime } from './format';
import { reportUIEvent, type UIEventRef } from './uiEvents';

type Body = (p: { card: UIDescriptor }) => React.ReactElement | null;

/** The registry. A component id not listed here is never drawn. */
export const REGISTRY: Partial<Record<UIDescriptor['component'], Body>> = {
  metric_card: ({ card }) => <MetricCardBody props={card.props} />,
  status_panel: ({ card }) => <StatusPanelBody props={card.props} />,
  data_table: ({ card }) => <DataTableBody props={card.props} title={card.title} />,
  report_viewer: ({ card }) => <ReportViewerBody props={card.props} />,
  chart_panel: ({ card }) => <ChartPanelBody id={card.id} props={card.props} />,
  conversation_carousel: ({ card }) => <Carousel card={card} />,
};

class CardBoundary extends React.Component<{ title: string; children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  componentDidCatch(error: unknown) {
    console.warn('genui: a card failed to draw', (error as Error)?.name);
  }

  render() {
    if (this.state.failed) {
      return <p role="status" style={{ margin: 0, color: 'var(--warn)' }}>The {this.props.title} card could not be drawn. The answer above still stands.</p>;
    }
    return this.props.children;
  }
}

function Drill({ card, onOpen }: { card: UIDescriptor; onOpen: () => void }) {
  const inRouter = useInRouterContext();
  const dd = card.drilldown;
  if (!dd) return null;
  const q = new URLSearchParams(dd.query).toString();
  const to = q ? `${dd.route}?${q}` : dd.route;
  const style: React.CSSProperties = { color: 'var(--chat-accent)', display: 'inline-flex', gap: 'var(--sp-1)', alignItems: 'center' };
  const body = <>{dd.label}<ExternalLink size="1em" aria-hidden="true" /></>;
  return inRouter
    ? <Link to={to} style={style} onClick={onOpen}>{body}</Link>
    : <a href={to} style={style} onClick={onOpen}>{body}</a>;
}

/** Why a request was refused, in the server's words where it gave them. */
function refusal(err: unknown): string {
  const r = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  if (typeof r?.data?.detail === 'string') return r.data.detail;
  return r?.status ? `The server answered ${r.status}.` : 'The server could not be reached.';
}

/** A saved turn's card: where it can be pinned from. */
export interface PinTarget { conversationId: string; messageId: string; toolIndex: number }
/** A card shown from the pinned workspace. */
export interface PinnedRef { pinId: string; onUnpin: () => void }

function copyText(card: UIDescriptor): string {
  const metrics = [
    ...((card.props.metrics as Metric[] | undefined) ?? []),
    ...((card.props.summary as Metric[] | undefined) ?? []),
  ];
  const lines = metrics.map(m => `${m.label}: ${metricText(m)}`);
  const p = card.provenance;
  if (p) lines.push(`Source: ${p.endpoint ? `GET ${p.endpoint}` : p.tool}, read ${shortTime(p.read_at)}`);
  return [card.title, ...lines].join('\n');
}

const iconButton: React.CSSProperties = {
  background: 'none', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', color: 'var(--chat-meta)',
  padding: 'var(--sp-1)', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 'var(--sp-1)', font: 'inherit',
};

export function GenUICard({ card, nested = false, pinTarget, pinned }: {
  card: UIDescriptor; nested?: boolean; pinTarget?: PinTarget; pinned?: PinnedRef;
}) {
  const [full, setFull] = useState(false);
  const [copied, setCopied] = useState(false);
  const [pinState, setPinState] = useState<{ status: 'idle' | 'busy' | 'pinned' | 'failed'; why?: string }>({ status: 'idle' });
  const ref: UIEventRef = pinned
    ? { pinId: pinned.pinId }
    : { conversationId: pinTarget?.conversationId, messageId: pinTarget?.messageId };
  const doPin = () => {
    if (!pinTarget) return;
    setPinState({ status: 'busy' });
    reportUIEvent('pin_to_workspace', card, ref);
    aiAssistantApi.pin(pinTarget.conversationId, pinTarget.messageId, pinTarget.toolIndex).then(
      () => {
        setPinState({ status: 'pinned' });
        window.dispatchEvent(new CustomEvent('genui:pins-changed'));
      },
      (err: unknown) => setPinState({ status: 'failed', why: refusal(err) }),
    );
  };
  const Body = REGISTRY[card.component];
  if (!Body) return null;
  const has = (id: string) => card.actions.some(a => a.id === id);
  const p = card.provenance;
  const stateNote = card.state === 'unavailable' || card.state === 'empty' || card.state === 'stale' ? card.state_reason : null;
  const frame: React.CSSProperties = full
    ? { position: 'fixed', inset: 'var(--sp-4)', zIndex: 60, overflow: 'auto', background: 'var(--chat-bubble-ai)',
        border: '1px solid var(--chat-bubble-ai-edge)', borderRadius: 'var(--r-sm)', padding: 'var(--sp-3)' }
    : { border: '1px solid var(--chat-bubble-ai-edge)', borderRadius: 'var(--r-sm)', padding: 'var(--sp-2)',
        background: 'var(--chat-bubble-ai)', minWidth: 0 };
  return (
    <section
      aria-label={card.title}
      data-genui={card.component}
      data-state={card.state}
      role={full ? 'dialog' : undefined}
      aria-modal={full ? true : undefined}
      onKeyDown={full ? e => { if (e.key === 'Escape') setFull(false); } : undefined}
      style={{ ...frame, fontSize: 'var(--fs-label)', whiteSpace: 'normal' }}
    >
      <header style={{ display: 'flex', justifyContent: 'space-between', gap: 'var(--sp-2)', alignItems: 'baseline', marginBottom: 'var(--sp-2)' }}>
        <strong style={{ color: 'var(--text)' }}>{card.title}</strong>
        {card.state !== 'ready' && (
          <span style={{ color: card.state === 'empty' ? 'var(--chat-meta)' : 'var(--warn)', textTransform: 'capitalize' }}>{card.state}</span>
        )}
      </header>
      {stateNote && <p role="status" style={{ margin: '0 0 var(--sp-2)', color: card.state === 'empty' ? 'var(--chat-meta)' : 'var(--warn)' }}>{stateNote}</p>}
      {/* An empty card has nothing to draw; its reason (above) is the whole message, said once. */}
      {card.state !== 'empty' && <CardBoundary title={card.title}><Body card={card} /></CardBoundary>}
      {!nested && (
        <footer style={{ marginTop: 'var(--sp-2)', display: 'flex', flexWrap: 'wrap', gap: 'var(--sp-2)', alignItems: 'center', justifyContent: 'space-between' }}>
          {p && (
            <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', minWidth: 0, overflowWrap: 'anywhere' }}>
              {p.endpoint ? `GET ${p.endpoint}` : p.tool} · read {shortTime(p.read_at)}
              {p.as_of ? ` · data as of ${shortTime(p.as_of)}` : ''}
              {p.note ? ` · ${p.note}` : ''}
            </span>
          )}
          <span style={{ display: 'flex', gap: 'var(--sp-2)', alignItems: 'center' }}>
            {pinState.status === 'failed' && (
              <span role="alert" style={{ color: 'var(--warn)' }}>Not pinned. {pinState.why}</span>
            )}
            {has('pin_to_workspace') && pinTarget && !pinned && (
              <button type="button" style={iconButton} aria-label={`Pin ${card.title} to your workspace`}
                disabled={pinState.status === 'busy' || pinState.status === 'pinned'} onClick={doPin}>
                <Pin size="1em" aria-hidden="true" />{pinState.status === 'pinned' ? 'Pinned' : 'Pin'}
              </button>
            )}
            {pinned && (
              <button type="button" style={iconButton} aria-label={`Unpin ${card.title}`}
                onClick={() => { reportUIEvent('unpin', card, ref); pinned.onUnpin(); }}>
                <PinOff size="1em" aria-hidden="true" />Unpin
              </button>
            )}
            {has('copy_values') && (
              <button type="button" style={iconButton} aria-label={`Copy ${card.title} values`}
                onClick={() => {
                  reportUIEvent('copy_values', card, ref);
                  void navigator.clipboard?.writeText(copyText(card)).then(() => setCopied(true), () => setCopied(false));
                }}>
                <Copy size="1em" aria-hidden="true" />{copied ? 'Copied' : 'Copy'}
              </button>
            )}
            {has('open_fullscreen') && (
              <button type="button" style={iconButton} aria-label={full ? `Close full screen ${card.title}` : `Open ${card.title} full screen`}
                aria-pressed={full} onClick={() => { reportUIEvent(full ? 'close_fullscreen' : 'open_fullscreen', card, ref); setFull(f => !f); }}>
                {full ? <Minimize2 size="1em" aria-hidden="true" /> : <Maximize2 size="1em" aria-hidden="true" />}
                {full ? 'Close' : 'Full screen'}
              </button>
            )}
            {has('open_drilldown') && <Drill card={card} onOpen={() => reportUIEvent('open_drilldown', card, ref)} />}
          </span>
        </footer>
      )}
    </section>
  );
}

function Carousel({ card }: { card: UIDescriptor }) {
  const children = ((card.props.children as unknown[]) ?? []).map(validateDescriptor).filter((c): c is UIDescriptor => c !== null);
  const [i, setI] = useState(0);
  const current = children[Math.min(i, children.length - 1)];
  if (!current) return null;
  return (
    <div role="group" aria-roledescription="carousel" aria-label={card.title}>
      <div style={{ display: 'flex', gap: 'var(--sp-1)', flexWrap: 'wrap', marginBottom: 'var(--sp-2)' }} role="tablist">
        {children.map((c, j) => (
          <button key={c.id} type="button" role="tab" aria-selected={j === i} onClick={() => setI(j)}
            style={{ ...iconButton, color: j === i ? 'var(--chat-accent)' : 'var(--chat-meta)' }}>{c.title}</button>
        ))}
      </div>
      <div role="tabpanel" aria-label={current.title}><GenUICard card={current} /></div>
    </div>
  );
}

/** The card for a tool outcome, or null (then the caller shows its plain summary). */
export function cardFor(outcome: { ui?: unknown }): UIDescriptor | null {
  const card = validateDescriptor(outcome.ui);
  return card && REGISTRY[card.component] ? card : null;
}
