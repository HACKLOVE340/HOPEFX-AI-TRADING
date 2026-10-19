/**
 * DocsPage.tsx
 * Public documentation hub — no auth required.
 *
 * Renders the platform documentation index with links to all major sections.
 * Content mirrors docs/index.md and docs/FAQ.md from the repository.
 * External GitHub doc links open in a new tab.
 */

import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { Activity, Banknote, BarChart2, BarChart3, BookOpen, Bot, Brain, ChevronRight, CircleDot, Code2, ExternalLink, Globe, Search, Settings, Shield, Trophy, Users, Zap } from 'lucide-react';

// ── Types ─────────────────────────────────────────────────────────────────────

interface DocSection {
  id: string;
  icon: React.ReactNode;
  title: string;
  color: string;
  entries: { label: string; href: string; external?: boolean; doc?: boolean }[];
}

// ── Doc sections ──────────────────────────────────────────────────────────────
// Document entries name a markdown file in this deployment's docs/ directory
// and open in the reader on this page (`GET /api/docs/{slug}`). Route entries
// ("Pricing", "Status") are ordinary client-side links.

const SECTIONS: DocSection[] = [
  {
    id: 'getting-started',
    icon: <Zap size={18} />,
    title: 'Getting Started',
    color: 'var(--link)',
    entries: [
      { label: 'Installation', href: 'INSTALLATION.md', doc: true },
      { label: 'Quick Start', href: 'QUICKSTART.md', doc: true },
      { label: 'OANDA Paper Trading Setup', href: 'oanda_paper_trading_setup.md', doc: true },
      { label: 'Setup Guide', href: 'SETUP_GUIDE.md', doc: true },
      { label: 'Architecture Overview', href: 'architecture.md', doc: true },
    ],
  },
  {
    id: 'trading',
    icon: <BarChart2 size={18} />,
    title: 'Trading & Strategies',
    color: 'var(--accent)',
    entries: [
      { label: 'Sample Strategies', href: 'SAMPLE_STRATEGIES.md', doc: true },
      { label: 'Order Flow Guide', href: 'ORDER_FLOW_GUIDE.md', doc: true },
      { label: 'Backtesting Guide', href: 'BACKTESTING_GUIDE.md', doc: true },
      { label: 'Asset Diversification', href: 'ASSET_DIVERSIFICATION.md', doc: true },
      { label: 'Prop Firm Guide', href: 'PROP_FIRM_GUIDE.md', doc: true },
    ],
  },
  {
    id: 'ml',
    icon: <Brain size={18} />,
    title: 'ML & AI',
    color: 'var(--gain)',
    entries: [
      { label: 'Model Performance', href: 'model_performance.md', doc: true },
      { label: 'ML Guide', href: 'ML_GUIDE.md', doc: true },
      { label: 'Architecture — ML', href: 'architecture.md', doc: true },
    ],
  },
  {
    id: 'risk',
    icon: <Shield size={18} />,
    title: 'Risk & Live Trading',
    color: 'var(--loss)',
    entries: [
      { label: 'Risk Management', href: 'RISK_MANAGEMENT.md', doc: true },
      { label: 'Live Trading Gate', href: 'live_trading_gate.md', doc: true },
      { label: 'Security', href: 'SECURITY.md', doc: true },
    ],
  },
  {
    id: 'api',
    icon: <Code2 size={18} />,
    title: 'API & Integration',
    color: 'var(--warn)',
    entries: [
      { label: 'API Reference', href: 'API_REFERENCE.md', doc: true },
      { label: 'API Guide', href: 'API_GUIDE.md', doc: true },
      { label: 'Mobile Guide', href: 'MOBILE_GUIDE.md', doc: true },
      { label: 'World Monitor Integration', href: 'WORLD_MONITOR_INTEGRATION.md', doc: true },
    ],
  },
  {
    id: 'ops',
    icon: <Settings size={18} />,
    title: 'Operations',
    color: 'var(--link)',
    entries: [
      { label: 'Deployment', href: 'DEPLOYMENT.md', doc: true },
      { label: 'Grafana Setup', href: 'GRAFANA_SETUP.md', doc: true },
      { label: 'Debugging', href: 'DEBUGGING.md', doc: true },
      { label: 'Troubleshooting', href: 'TROUBLESHOOTING.md', doc: true },
      { label: 'FAQ', href: 'FAQ.md', doc: true },
    ],
  },
  {
    id: 'monetization',
    icon: <Globe size={18} />,
    title: 'Monetization & Community',
    color: 'var(--accent)',
    entries: [
      { label: 'Pricing & Plans',  href: '/pricing' },
      { label: 'Monetization', href: 'MONETIZATION.md', doc: true },
      { label: 'Community', href: 'COMMUNITY.md', doc: true },
      { label: 'Contributing', href: 'CONTRIBUTING.md', doc: true },
      { label: 'Roadmap', href: 'roadmap.md', doc: true },
    ],
  },
  {
    id: 'platform',
    icon: <Users size={18} />,
    title: 'Platform Status',
    color: 'var(--accent)',
    entries: [
      { label: 'System Status',  href: '/system-status' },
      { label: 'Terms of Service', href: '/terms' },
      { label: 'Privacy Policy', href: '/privacy' },
    ],
  },
];

// ── FAQ data ──────────────────────────────────────────────────────────────────
// Sourced from docs/FAQ.md — key questions only for the inline panel.

const FAQ_ITEMS: { q: string; a: string }[] = [
  {
    q: 'How much does HOPEFX cost?',
    a: 'Free plan is available indefinitely. Paid plans start at $1,800/mo (Starter), $4,500/mo (Professional), $7,500/mo (Enterprise), and $10,000/mo (Elite). Annual billing gives 2 months free (~17% off).',
  },
  {
    q: 'Is there a free trial?',
    a: 'The Free plan is available indefinitely with no credit card required. The Professional plan includes a 14-day free trial.',
  },
  {
    q: 'What brokers are supported?',
    a: 'OANDA (practice + live), Interactive Brokers, Alpaca, Binance, Bybit, MetaTrader 5, and 100+ exchanges via CCXT. Paper trading is built-in and requires no broker account.',
  },
  {
    q: 'What ML models power the signals?',
    a: 'XGBoost stacking ensemble with 176 features (66.4% OOS accuracy). Online learning via SGD + EWC updates the model hourly. LSTM and Random Forest are also available.',
  },
  {
    q: 'Can I self-host HOPEFX?',
    a: 'Yes. Under AGPL-3.0 you can self-host for personal trading. Commercial use or SaaS deployment requires a separate commercial license.',
  },
  {
    q: 'What payment methods are accepted?',
    a: 'Credit/debit cards via Stripe, bank transfers, Flutterwave, Paystack, and cryptocurrency (BTC, ETH, USDT TRC20/ERC20/BEP20).',
  },
];

// ── Components ────────────────────────────────────────────────────────────────

function FAQItem({ q, a }: { q: string; a: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border border-terminal-border rounded-xl overflow-hidden">
      <button
        onClick={() => setOpen(v => !v)}
        className="w-full flex items-center justify-between px-5 py-4 text-left bg-terminal-surface hover:bg-terminal-raised transition-colors"
      >
        <span className="text-sm font-semibold text-slate-200">{q}</span>
        <ChevronRight
          size={16}
          className={`text-slate-500 shrink-0 transition-transform duration-200 ${open ? 'rotate-90' : ''}`}
        />
      </button>
      {open && (
        <div className="px-5 py-4 bg-terminal-bg border-t border-terminal-border">
          <p className="text-sm text-slate-400 leading-relaxed">{a}</p>
        </div>
      )}
    </div>
  );
}

// ── The reader ────────────────────────────────────────────────────────────────

/**
 * A guide, opened where the reader is.
 *
 * Every card here used to be an outbound link to `github.com/…/blob/main/docs`.
 * That made the page's answer to "how do I install this?" a departure it never
 * declared, and the drill-down census scored it as one (F-35). The markdown is
 * already in the repository this app serves, so `GET /api/docs/{slug}` publishes
 * it and this panel renders it on the page.
 *
 * The renderer is deliberately small and never injects HTML: headings, lists,
 * fenced code and paragraphs become React nodes, and inline `code`/`**bold**`
 * are the only inline forms honoured. A document this cannot style is still
 * shown, as text — nothing is dropped and nothing is executed.
 */
const InlineMarks: React.FC<{ text: string; onOpenDoc?: (slug: string) => void }> = ({ text, onOpenDoc }) => {
  const parts: React.ReactNode[] = [];
  // `code`, **bold**, [text](href). A link that names another markdown document
  // in this directory opens it in the same reader; anything else keeps its text
  // and shows its destination rather than pretending it is reachable.
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)\s]+\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith('`')) {
      parts.push(
        <code key={`c${key}`} className="rounded bg-[var(--raised)] px-s1 text-[var(--link)]"
          style={{ fontSize: '0.94em' }}>{token.slice(1, -1)}</code>,
      );
    } else if (token.startsWith('**')) {
      parts.push(<strong key={`b${key}`}>{token.slice(2, -2)}</strong>);
    } else {
      const link = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(token);
      const label = link?.[1] ?? token;
      const href = link?.[2] ?? '';
      const slug = href.split('#')[0]?.split('/').pop() ?? '';
      if (onOpenDoc && /^[A-Za-z0-9._-]+\.md$/.test(slug)) {
        parts.push(
          <button key={`l${key}`} type="button" onClick={() => onOpenDoc(slug)}
            className="bg-transparent border-0 cursor-pointer underline text-[var(--link)]"
            style={{ fontSize: 'inherit', padding: 0 }}>
            {label}
          </button>,
        );
      } else {
        parts.push(
          <span key={`l${key}`} className="text-[var(--text-dim)]">
            {label} <span className="text-[var(--text-faint)]">({href})</span>
          </span>,
        );
      }
    }
    last = match.index + token.length;
    key += 1;
  }
  if (last < text.length) parts.push(text.slice(last));
  return <>{parts}</>;
};

const MarkdownView: React.FC<{ markdown: string; onOpenDoc?: (slug: string) => void }> = ({ markdown, onOpenDoc }) => {
  const blocks: React.ReactNode[] = [];
  const lines = markdown.split('\n');
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = (line ?? '').trimEnd();
    if (!trimmed.trim()) { i += 1; continue; }

    if (/^```/.test(trimmed)) {
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !/^```/.test((lines[i] ?? '').trim())) { code.push(lines[i] ?? ''); i += 1; }
      i += 1; // the closing fence
      blocks.push(
        <pre key={`k${key++}`} className="overflow-x-auto rounded border border-terminal-border bg-terminal-bg p-card text-body text-[var(--text)] m-0">
          <code>{code.join('\n')}</code>
        </pre>,
      );
      continue;
    }

    const heading = /^(#{1,4})\s+(.*)$/.exec(trimmed);
    if (heading) {
      const level = heading[1]?.length ?? 1;
      const text = heading[2] ?? '';
      const size = level <= 2 ? 'var(--fs-title)' : 'var(--fs-value)';
      blocks.push(
        <div key={`k${key++}`} role="heading" aria-level={Math.min(level, 6)}
          className="font-semibold text-[var(--text-strong)]"
          style={{ fontSize: size, marginTop: level <= 2 ? 18 : 12 }}>
          <InlineMarks text={text} onOpenDoc={onOpenDoc} />
        </div>,
      );
      i += 1;
      continue;
    }

    const quote = /^>\s?(.*)$/.exec(trimmed);
    if (quote) {
      const quoted: string[] = [];
      while (i < lines.length && /^>\s?/.test((lines[i] ?? '').trim())) {
        quoted.push((lines[i] ?? '').trim().replace(/^>\s?/, ''));
        i += 1;
      }
      blocks.push(
        <blockquote key={`k${key++}`}
          className="m-0 border-l-2 border-[var(--border-strong)] pl-s3 text-body text-[var(--text-dim)]">
          {quoted.map((part, n) => <p key={n} className="m-0"><InlineMarks text={part} onOpenDoc={onOpenDoc} /></p>)}
        </blockquote>,
      );
      continue;
    }

    if (/^([-*+]|\d+[.)])\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i] ?? '')) {
        items.push((lines[i] ?? '').replace(/^\s*([-*+]|\d+[.)])\s+/, ''));
        i += 1;
      }
      blocks.push(
        <ul key={`k${key++}`} className="m-0 pl-5 text-body text-[var(--text-dim)]" style={{ lineHeight: 1.6 }}>
          {items.map((item, n) => <li key={n}><InlineMarks text={item} onOpenDoc={onOpenDoc} /></li>)}
        </ul>,
      );
      continue;
    }

    if (/^\|/.test(trimmed)) {
      const rows: string[] = [];
      while (i < lines.length && /^\s*\|/.test(lines[i] ?? '')) { rows.push((lines[i] ?? '').trim()); i += 1; }
      blocks.push(
        <pre key={`k${key++}`} className="overflow-x-auto rounded border border-terminal-border bg-terminal-bg p-card text-body text-[var(--text-dim)] m-0">
          <code>{rows.join('\n')}</code>
        </pre>,
      );
      continue;
    }

    const prose: string[] = [];
    while (i < lines.length) {
      const candidate = lines[i] ?? '';
      if (!candidate.trim() || /^```/.test(candidate.trim()) || /^#{1,4}\s/.test(candidate) || /^\s*([-*+]|\d+[.)])\s+/.test(candidate) || /^\s*\|/.test(candidate)) break;
      prose.push(candidate);
      i += 1;
    }
    blocks.push(
      <p key={`k${key++}`} className="m-0 text-body text-[var(--text-dim)]" style={{ lineHeight: 1.65 }}>
        <InlineMarks text={prose.join(' ')} onOpenDoc={onOpenDoc} />
      </p>,
    );
  }
  return <div className="flex flex-col gap-s3">{blocks}</div>;
};

const DocReader: React.FC<{ slug: string; label: string; onClose: () => void }> = ({ slug, label, onClose }) => {
  const [active, setActive] = useState(slug);
  const [phase, setPhase] = useState<'loading' | 'ready' | 'refused'>('loading');
  const [markdown, setMarkdown] = useState('');
  const [title, setTitle] = useState(label);
  const [reason, setReason] = useState('');

  // Opening a document from inside another document replaces the content of the
  // same panel — the reader does not stack or spawn a second surface.
  useEffect(() => { setActive(slug); }, [slug]);

  useEffect(() => {
    let live = true;
    setPhase('loading');
    api.get<{ markdown: string; title: string }>(`/docs/${active}`)
      .then(r => {
        if (!live) return;
        setMarkdown(String(r.data?.markdown ?? ''));
        setTitle(String(r.data?.title || active));
        setPhase('ready');
      })
      .catch(e => {
        if (!live) return;
        setReason(extractApiError(e, 'The server refused the read.'));
        setPhase('refused');
      });
    return () => { live = false; };
  }, [active]);

  return (
    <section id="docs-reader" aria-label={`Document: ${title}`}
      className="border border-[var(--border-strong)] rounded-xl bg-terminal-surface p-card flex flex-col gap-s3">
      <div className="flex flex-wrap items-center justify-between gap-s2">
        <div>
          <h3 className="m-0 text-title font-bold text-[var(--text-strong)]">{title}</h3>
          <p className="m-0 text-label text-[var(--text-faint)]">{active} · read from this deployment’s docs directory</p>
        </div>
        <button type="button" onClick={onClose}
          className="min-h-touch px-control-x py-control-y rounded border border-terminal-border text-body font-semibold text-[var(--text-dim)] cursor-pointer hover:text-[var(--text)] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus)]">
          Close document
        </button>
      </div>
      {phase === 'loading' && (
        <p className="m-0 text-body text-[var(--text-dim)]">Reading {active} from the server…</p>
      )}
      {phase === 'refused' && (
        <p className="m-0 text-body text-[var(--loss)]">
          {title} ({active}) could not be read: {reason} Nothing was opened and no other page was visited.
        </p>
      )}
      {phase === 'ready' && (
        <MarkdownView
          markdown={markdown}
          onOpenDoc={(next) => { if (next !== active) setActive(next); }}
        />
      )}
    </section>
  );
};

// ── Main page ─────────────────────────────────────────────────────────────────

const DocsPage: React.FC = () => {
  const [query, setQuery] = useState('');
  const [openDoc, setOpenDoc] = useState<{ slug: string; label: string } | null>(null);

  const filtered = query.trim()
    ? SECTIONS.map(s => ({
        ...s,
        entries: s.entries.filter(e =>
          e.label.toLowerCase().includes(query.toLowerCase()) ||
          s.title.toLowerCase().includes(query.toLowerCase())
        ),
      })).filter(s => s.entries.length > 0)
    : SECTIONS;

  return (
    <PageShell
      // The brand band runs the width of the page and the sections keep their
      // own 900px column, so a max-width here would letterbox the band — a
      // migration that changes what the page displays. `full` is the width
      // that does not. The band still sits inside the shell's horizontal
      // padding (12-24px by breakpoint) rather than touching the viewport
      // edge; that is the one visual difference, and it is the gutter every
      // other page already has.
      width="full"
      hero={
        <div
          style={{
            borderBottom: '1px solid var(--border)',
            background: 'var(--bg)',
            padding: '48px 24px 40px',
          }}
        >
          <div style={{ maxWidth: 900, margin: '0 auto' }}>
            {/* Breadcrumb */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 20 }}>
              <Link to="/dashboard" style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none' }}
                onMouseEnter={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
                onMouseLeave={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
              >Dashboard</Link>
              <ChevronRight size={12} style={{ color: 'var(--text-faint)' }} />
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>Documentation</span>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
              <div style={{
                width: 40, height: 40, borderRadius: 10,
                background: 'rgb(var(--info-rgb) / 0.09)', border: '1px solid rgb(var(--info-rgb) / 0.25)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
              }}>
                <BookOpen size={20} style={{ color: 'var(--accent)' }} />
              </div>
              <h1 style={{ fontSize: 'var(--fs-hero)', fontWeight: 800, letterSpacing: '-0.5px', margin: 0 }}>
                HOPE<span style={{ color: 'var(--accent)' }}>FX</span> Documentation
              </h1>
            </div>

            <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-value)', margin: '0 0 28px', lineHeight: 1.6 }}>
              AI-powered gold and forex trading platform. Automated strategies, real-time signals,
              and institutional-grade risk management.
            </p>

            {/* System status badge */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 28 }}>
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: 6,
                background: 'color-mix(in srgb, var(--gain) 6%, var(--surface))', border: '1px solid color-mix(in srgb, var(--gain) 14%, var(--surface))',
                color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 600,
                padding: '4px 12px', borderRadius: 20,
              }}>
                <Activity size={11} />
                ML model: 66.4% OOS accuracy · 108 API endpoints · 2,560+ tests
              </span>
            </div>

            {/* Search */}
            <div style={{ position: 'relative', maxWidth: 480 }}>
              <Search
                size={15}
                style={{
                  position: 'absolute', left: 14, top: '50%',
                  transform: 'translateY(-50%)', color: 'var(--text-faint)',
                }}
              />
              <input aria-label="Search documentation"
                type="text"
                placeholder="Search documentation…"
                value={query}
                onChange={e => setQuery(e.target.value)}
                style={{
                  width: '100%', boxSizing: 'border-box',
                  background: 'var(--surface)', border: '1px solid var(--border)',
                  borderRadius: 10, color: 'var(--text)', fontSize: 'var(--fs-body)',
                  padding: '10px 14px 10px 40px', outline: 'none',
                }}
              />
            </div>
          </div>
        </div>
      }
    >
      {/* Doc sections grid */}
      <div style={{ maxWidth: 900, margin: '0 auto', padding: '40px 24px' }}>
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))',
          gap: 20,
          marginBottom: 56,
        }}>
          {filtered.map(section => (
            <div
              key={section.id}
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                borderRadius: 14,
                padding: '20px 22px',
              }}
            >
              {/* Section header */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
                <div style={{
                  width: 34, height: 34, borderRadius: 8,
                  background: `${section.color}18`,
                  border: `1px solid ${section.color}30`,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  color: section.color, flexShrink: 0,
                }}>
                  {section.icon}
                </div>
                <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text)' }}>
                  {section.title}
                </span>
              </div>

              {/* Links */}
              <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                {section.entries.map(entry => (
                  <li key={entry.label}>
                    {entry.doc ? (
                      // F-35: these were outbound links to GitHub, so the page's
                      // answer to a question was to leave it. A document opens
                      // in the reader below, on this page.
                      <button
                        type="button"
                        onClick={() => setOpenDoc({ slug: entry.href, label: entry.label })}
                        aria-expanded={openDoc?.slug === entry.href}
                        aria-controls="docs-reader"
                        style={{
                          display: 'flex', alignItems: 'center', gap: 6, width: '100%',
                          color: 'var(--text-dim)', fontSize: 'var(--fs-body)', textAlign: 'left',
                          background: 'transparent', border: 0, cursor: 'pointer',
                          padding: '5px 0', transition: 'color 0.15s',
                        }}
                        onMouseOver={e => { (e.currentTarget as HTMLButtonElement).style.color = 'var(--text)'; }}
                        onMouseOut={e => { (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-faint)'; }}
                      >
                        <ChevronRight size={12} style={{ color: 'var(--text-faint)', flexShrink: 0 }} />
                        {entry.label}
                      </button>
                    ) : (
                      <Link
                        to={entry.href}
                        // A route label says the place ("Pricing", "Status"), so
                        // following it is declared; a document label names the
                        // document, and the document opens here instead.
                        style={{
                          display: 'flex', alignItems: 'center', gap: 6,
                          color: 'var(--text-dim)', fontSize: 'var(--fs-body)', textDecoration: 'none',
                          padding: '5px 0', transition: 'color 0.15s',
                        }}
                        onMouseOver={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text)'; }}
                        onMouseOut={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
                      >
                        <ChevronRight size={12} style={{ color: 'var(--text-faint)', flexShrink: 0 }} />
                        {entry.label}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        {openDoc && (
          <div style={{ marginBottom: 32 }}>
            <DocReader slug={openDoc.slug} label={openDoc.label} onClose={() => setOpenDoc(null)} />
          </div>
        )}

        {/* FAQ section */}
        <div style={{ marginBottom: 56 }}>
          <h2 style={{
            fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)',
            marginBottom: 20, letterSpacing: '-0.3px',
          }}>
            Frequently Asked Questions
          </h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {FAQ_ITEMS.map(item => (
              <FAQItem key={item.q} q={item.q} a={item.a} />
            ))}
          </div>
          <p style={{ marginTop: 16, fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
            More questions?{' '}
            <button
              type="button"
              onClick={() => setOpenDoc({ slug: 'FAQ.md', label: 'Frequently Asked Questions' })}
              aria-expanded={openDoc?.slug === 'FAQ.md'}
              aria-controls="docs-reader"
              style={{
                color: 'var(--accent)', background: 'transparent', border: 0, padding: 0,
                cursor: 'pointer', fontSize: 'var(--fs-body)', textDecoration: 'underline',
              }}
            >
              Read the full FAQ here
            </button>
          </p>
        </div>

        {/* Quick navigation */}
        <CrossLinkBar title="Quick Links" style={{ marginBottom: 32 }} links={[
          { label: 'Dashboard',    href: '/dashboard',  icon: BarChart3, color: 'var(--link)' },
          { label: 'Trade',        href: '/trade',      icon: Zap, color: 'var(--gain)' },
          { label: 'Pricing',      href: '/pricing',    icon: Banknote, color: 'var(--warn)' },
          { label: 'Status',       href: '/system-status', icon: CircleDot, color: 'var(--gain)' },
          { label: 'AI Strategy',  href: '/ai-strategy',icon: Bot, color: 'var(--ai-model)' },
          { label: 'Leaderboard',  href: '/leaderboard',icon: Trophy, color: 'var(--warn)' },
        ]} />

        {/* Footer links */}
        <div style={{
          borderTop: '1px solid var(--border)',
          paddingTop: 28,
          display: 'flex',
          flexWrap: 'wrap',
          gap: 16,
          alignItems: 'center',
          justifyContent: 'space-between',
        }}>
          <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
            {[
              { label: 'Pricing', to: '/pricing' },
              { label: 'Terms',   to: '/terms' },
              { label: 'Privacy', to: '/privacy' },
              { label: 'Status',  to: '/system-status' },
              { label: 'Dashboard', to: '/dashboard' },
              { label: 'Trade',   to: '/trade' },
            ].map(l => (
              <Link
                key={l.label}
                to={l.to}
                style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none' }}
                onMouseEnter={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
                onMouseLeave={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
              >
                {l.label}
              </Link>
            ))}
          </div>
          <a
            href="https://github.com/HACKLOVE340/HOPEFX-AI-TRADING"
            target="_blank"
            rel="noopener noreferrer"
            style={{
              display: 'inline-flex', alignItems: 'center', gap: 6,
              color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none',
            }}
            onMouseOver={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
            onMouseOut={e => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
          >
            <ExternalLink size={12} />
            View on GitHub
          </a>
        </div>
      </div>
    </PageShell>
  );
};

export default DocsPage;
