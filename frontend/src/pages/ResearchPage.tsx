/**
 * Research page — AI-powered market research notebooks.
 *
 * Wires to:
 *   GET  /api/research/notebooks        — list notebooks
 *   POST /api/research/notebooks        — create notebook
 *   GET  /api/research/notebooks/{id}   — get notebook
 *   POST /api/research/notebooks/{id}/run — execute notebook
 *   GET  /api/research/templates        — available templates
 *
 * Requires: enterprise plan
 */

import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import React, { useState, useCallback, useMemo } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { RelatedPages } from '../components';
import { Bot, Cpu, FlaskConical, Hourglass, LineChart, Microscope, Play, Sparkles, X } from 'lucide-react';
import { researchApi, NOTEBOOK_RESTRICTED_MESSAGE } from '../hooks/useApi';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { useStore, selectUser } from '../store';
import { isSuperAdmin } from '../lib/subscription';

// ── Types ─────────────────────────────────────────────────────────────────────

interface Notebook {
  notebook_id: string;
  title: string;
  description: string;
  status: 'draft' | 'running' | 'completed' | 'error';
  template: string;
  symbol: string;
  timeframe: string;
  created_at: string;
  updated_at: string;
  results?: NotebookResults;
}

interface NotebookResults {
  summary: string;
  signals: Signal[];
  charts: ChartData[];
  metrics: Record<string, number>;
  generated_at: string;
}

interface Signal {
  type: string;
  direction: 'bullish' | 'bearish' | 'neutral';
  confidence: number;
  description: string;
}

interface ChartData {
  title: string;
  type: string;
  data: unknown;
}

interface Template {
  id: string;
  name: string;
  description: string;
  category: string;
  required_inputs: string[];
}

// researchApi is imported from hooks/useApi

// ── Sub-components ────────────────────────────────────────────────────────────

const STATUS_COLORS: Record<string, string> = {
  draft:     'var(--text-muted)',
  running:   'var(--warn)',
  completed: 'var(--gain)',
  error:     'var(--loss)',
};

const DIRECTION_COLORS: Record<string, string> = {
  bullish: 'var(--gain)',
  bearish: 'var(--loss)',
  neutral: 'var(--text-dim)',
};

function StatusBadge({ status }: { status: string }) {
  return (
    <span style={{
      padding: '2px 8px', borderRadius: 4, fontSize: 'var(--fs-label)', fontWeight: 600,
      background: `${STATUS_COLORS[status] ?? 'var(--text-muted)'}22`,
      color: STATUS_COLORS[status] ?? 'var(--text-muted)',
      border: `1px solid ${STATUS_COLORS[status] ?? 'var(--text-muted)'}44`,
      textTransform: 'uppercase',
    }}>
      {status}
    </span>
  );
}

function SignalCard({ signal }: { signal: Signal }) {
  return (
    <div style={{
      background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8,
      padding: '12px 16px', display: 'flex', alignItems: 'flex-start', gap: 12,
    }}>
      <div style={{
        width: 8, height: 8, borderRadius: '50%', marginTop: 5, flexShrink: 0,
        background: DIRECTION_COLORS[signal.direction] ?? 'var(--text-dim)',
      }} />
      <div style={{ flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>{signal.type}</span>
          <span style={{ fontSize: 'var(--fs-label)', color: DIRECTION_COLORS[signal.direction] ?? 'var(--text-dim)', fontWeight: 600 }}>
            {signal.direction.toUpperCase()}
          </span>
          <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginLeft: 'auto' }}>
            {Number.isFinite(signal.confidence) ? (signal.confidence * 100).toFixed(0) : '—'}% confidence
          </span>
        </div>
        <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', margin: 0 }}>{signal.description}</p>
      </div>
    </div>
  );
}

function MetricsGrid({ metrics }: { metrics: Record<string, number> }) {
  const entries = Object.entries(metrics);
  if (!entries.length) return null;
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 8 }}>
      {entries.map(([key, val]) => (
        <div key={key} style={{
          background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 12px',
        }}>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 4, textTransform: 'capitalize' }}>
            {key.replace(/_/g, ' ')}
          </div>
          <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)' }}>
            {typeof val === 'number' ? (Number.isFinite(val) ? val.toFixed(2) : '—') : val}
          </div>
        </div>
      ))}
    </div>
  );
}

// ── Create notebook modal ─────────────────────────────────────────────────────

interface CreateModalProps {
  templates: Template[];
  onClose: () => void;
  onCreate: (data: { title: string; template: string; symbol: string; timeframe: string; description: string }) => void;
  creating: boolean;
}

function CreateModal({ templates, onClose, onCreate, creating }: CreateModalProps) {
  const [title, setTitle]         = useState('');
  const [template, setTemplate]   = useState(templates[0]?.id ?? '');
  const [symbol, setSymbol]       = useState('XAUUSD');
  const [timeframe, setTimeframe] = useState('H1');
  const [description, setDesc]    = useState('');

  const TIMEFRAMES = ['M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1'];
  // The picker lists the server catalogue: a modal offering eight of the
  // seventeen traded symbols is a limit nobody set.
  const st = useTradeableSymbols();

  return (
    <div style={{
      position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', zIndex: 1000,
      display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
    }}>
      <div style={{
        background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
        padding: 24, width: '100%', maxWidth: 480,
      }}>
        <h2 style={{ margin: '0 0 20px', fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)' }}>
          New Research Notebook
        </h2>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            <span id="research-notebook-title-label">Title</span>
            <input aria-labelledby="research-notebook-title-label" value={title} onChange={e => setTitle(e.target.value)} placeholder="e.g. XAUUSD Weekly Analysis"
              style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)', boxSizing: 'border-box' }} />
          </label>
          <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            Template
            <select value={template} onChange={e => setTemplate(e.target.value)}
              style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
              {templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </label>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Symbol
              <select value={symbol} onChange={e => setSymbol(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                  borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
                {st.symbols.map((r) => <option key={r.symbol} value={r.symbol}>{r.label}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Timeframe
              <select value={timeframe} onChange={e => setTimeframe(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                  borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
                {TIMEFRAMES.map(tf => <option key={tf} value={tf}>{tf}</option>)}
              </select>
            </label>
          </div>
          <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            <span id="research-notebook-description-label">Description (optional)</span>
            <textarea aria-labelledby="research-notebook-description-label" value={description} onChange={e => setDesc(e.target.value)} rows={2}
              style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)', resize: 'vertical', boxSizing: 'border-box' }} />
          </label>
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 20 }}>
          <button onClick={() => onCreate({ title, template, symbol, timeframe, description })}
            disabled={!title.trim() || !template || creating}
            style={{ flex: 1, padding: '9px 0', background: 'var(--accent)', color: 'var(--accent-ink)', border: 'none',
              borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: creating ? 'not-allowed' : 'pointer',
              opacity: (!title.trim() || !template || creating) ? 0.5 : 1 }}>
            {creating ? 'Creating…' : 'Create Notebook'}
          </button>
          <button onClick={onClose}
            style={{ padding: '9px 16px', background: 'var(--surface-hover)', color: 'var(--text-dim)', border: 'none',
              borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer' }}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

/** The research board: the notebook list and the template catalogue, both already fetched here. */
export function researchBoardConfig({ notebooks, notebooksLoading, templates }: {
  notebooks?: { notebooks: Notebook[]; total?: number } | null;
  notebooksLoading: boolean;
  templates?: { templates: Template[] } | null;
}): AutoBoardConfig {
  return {
    id: 'research',
    title: 'Research board',
    sources: [
      {
        id: 'notebooks',
        label: 'Notebooks',
        endpoint: '/api/research/notebooks',
        state: notebooksLoading ? 'loading' : notebooks ? 'ready' : 'error',
        error: notebooks ? null : 'the notebook list did not answer',
        payload: notebooks,
        note: notebooks ? `${notebooks.total ?? notebooks.notebooks?.length ?? 0} notebooks` : null,
      },
      {
        id: 'templates',
        label: 'Templates',
        endpoint: '/api/research/templates',
        state: templates ? 'ready' : 'loading',
        payload: templates,
      },
    ],
  };
}

const ResearchPage: React.FC = () => {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [selected, setSelected]   = useState<Notebook | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const user = useStore(selectUser);
  const canRun = !!user && isSuperAdmin(user.role);

  const { data: nbData, isLoading: nbLoading } = useQuery({
    queryKey: ['research-notebooks'],
    queryFn: () => researchApi.listNotebooks().then(r => r.data as { notebooks: Notebook[]; total: number }),
    refetchInterval: 10_000,
  });

  const { data: tplData } = useQuery({
    queryKey: ['research-templates'],
    queryFn: () => researchApi.getTemplates().then(r => r.data as { templates: Template[] }),
  });

  const board = useMemo<AutoBoardConfig>(
    () => researchBoardConfig({ notebooks: nbData, notebooksLoading: nbLoading, templates: tplData }),
    [nbData, nbLoading, tplData],
  );

  const createMut = useMutation({
    mutationFn: (body: { title: string; template: string; symbol: string; timeframe: string; description: string }) =>
      researchApi.createNotebook(body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['research-notebooks'] }); setShowCreate(false); },
  });

  const runMut = useMutation({
    mutationFn: (id: string) => researchApi.runNotebook(id),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['research-notebooks'] });
      setSelected(res.data as Notebook);
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => researchApi.deleteNotebook(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['research-notebooks'] }); setSelected(null); },
  });

  const notebooks = nbData?.notebooks ?? [];
  const templates = tplData?.templates ?? [];

  const handleCreate = useCallback((data: { title: string; template: string; symbol: string; timeframe: string; description: string }) => {
    createMut.mutate(data);
  }, [createMut]);

  return (
    <PageShell reads={false}
      width="wide" title="Research"
      subtitle="AI-powered market analysis notebooks — enterprise tier"
      actions={<><button onClick={() => setShowCreate(true)}
          style={{ padding: '9px 18px', background: 'var(--accent)', color: 'var(--accent-ink)', border: 'none',
            borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer' }}>
          + New Notebook
        </button></>}
    >

      <PayloadWorkspace config={board} testId="research-workspace" height={260} />

      {/* Header */}


      <div style={{ display: 'grid', gridTemplateColumns: selected ? '320px 1fr' : '1fr', gap: 20 }}>
        {/* Notebook list */}
        <div>
          {nbLoading && (
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: 20, textAlign: 'center' }}>Loading notebooks…</div>
          )}
          {!nbLoading && notebooks.length === 0 && (
            <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
              padding: 40, textAlign: 'center' }}>
              <Microscope size={30} strokeWidth={1.5} aria-hidden style={{ marginBottom: 12, color: 'var(--text-faint)' }} />
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 8 }}>No research notebooks yet</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 16 }}>Create one to start AI-powered market analysis</div>
              <button onClick={() => navigate('/ai-strategy')}
                style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--gain) 14%, var(--surface))', border: '1px solid color-mix(in srgb, var(--gain) 14%, var(--surface))', borderRadius: 8, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
                <Bot size="1em" aria-hidden /> AI Strategy
              </button>
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {notebooks.map(nb => (
              <div key={nb.notebook_id}
                onClick={() => setSelected(nb)}
                style={{
                  background: selected?.notebook_id === nb.notebook_id ? 'var(--accent-soft)' : 'var(--raised)',
                  border: `1px solid ${selected?.notebook_id === nb.notebook_id ? 'var(--link)' : 'var(--border-strong)'}`,
                  borderRadius: 10, padding: '14px 16px', cursor: 'pointer',
                  transition: 'border-color 0.15s',
                }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                  <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>{nb.title}</span>
                  <StatusBadge status={nb.status} />
                </div>
                <div style={{ display: 'flex', gap: 8, fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                  <span>{nb.symbol}</span>
                  <span>·</span>
                  <span>{nb.timeframe}</span>
                  <span>·</span>
                  <span>{nb.template}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Notebook detail */}
        {selected && (
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 24 }}>
            <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 20 }}>
              <div>
                <h2 style={{ margin: '0 0 4px', fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text)' }}>{selected.title}</h2>
                <div style={{ display: 'flex', gap: 8, fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
                  <span>{selected.symbol}</span><span>·</span>
                  <span>{selected.timeframe}</span><span>·</span>
                  <StatusBadge status={selected.status} />
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  onClick={() => runMut.mutate(selected.notebook_id)}
                  aria-label="Run notebook"
                  title={canRun ? undefined : NOTEBOOK_RESTRICTED_MESSAGE}
                  disabled={!canRun || runMut.isPending || selected.status === 'running'}
                  style={{ padding: '7px 14px', background: 'var(--gain)', color: 'var(--on-gain)', border: 'none',
                    borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                    opacity: (!canRun || runMut.isPending || selected.status === 'running') ? 0.5 : 1 }}>
                  {selected.status === 'running' ? <><Hourglass size="1em" aria-hidden="true" /> Running…</> : <><Play size="1em" aria-hidden="true" /> Run</>}
                </button>
                <button
                  onClick={() => deleteMut.mutate(selected.notebook_id)}
                  disabled={deleteMut.isPending}
                  style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))', color: 'var(--loss)', border: '1px solid color-mix(in srgb, var(--loss) 11%, var(--surface))',
                    borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer' }}>
                  Delete
                </button>
                <button onClick={() => setSelected(null)}
                  style={{ padding: '7px 10px', background: 'var(--surface-hover)', color: 'var(--text-dim)', border: 'none',
                    borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer' }}>
                  <X size="1em" aria-hidden />
                </button>
              </div>
            </div>

            {!canRun && (
              <p role="note" style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 12 }}>
                {NOTEBOOK_RESTRICTED_MESSAGE}
              </p>
            )}
            {runMut.error && (
              <p role="alert" style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)', marginBottom: 12 }}>
                {(runMut.error as Error).message}
              </p>
            )}
            {selected.description && (
              <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 20 }}>{selected.description}</p>
            )}

            {selected.results ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                {/* Summary */}
                <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: 16 }}>
                  <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', marginBottom: 8, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                    Summary
                  </div>
                  <p style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6 }}>{selected.results.summary}</p>
                </div>

                {/* Metrics */}
                {Object.keys(selected.results.metrics).length > 0 && (
                  <div>
                    <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', marginBottom: 10, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                      Metrics
                    </div>
                    <MetricsGrid metrics={selected.results.metrics} />
                  </div>
                )}

                {/* Signals */}
                {selected.results.signals.length > 0 && (
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                        Signals ({selected.results.signals.length})
                      </div>
                      <button
                        onClick={() => navigate('/ai-strategy', { state: { signals: selected.results?.signals ?? [], source: 'research', title: selected.title } })}
                        style={{
                          padding: '4px 12px', borderRadius: 5, cursor: 'pointer',
                          background: 'color-mix(in srgb, var(--ai-model) 10%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.1)',
                          color: 'var(--ai-model)', fontSize: 'var(--fs-label)', fontWeight: 700, fontFamily: 'inherit',
                        }}
                        title="Use these research signals to generate a trading strategy"
                      >
                        <Cpu size={14} strokeWidth={2} aria-hidden /> Convert to strategy
                      </button>
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {selected.results.signals.map((s, i) => <SignalCard key={i} signal={s} />)}
                    </div>
                  </div>
                )}

                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', textAlign: 'right' }}>
                  Generated {new Date(selected.results.generated_at).toLocaleString()}
                </div>
              </div>
            ) : (
              <div style={{ textAlign: 'center', padding: '40px 0', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
                {selected.status === 'running'
                  ? <><Hourglass size="1em" aria-hidden="true" /> Analysis in progress…</>
                  : 'Click ▶ Run to execute this notebook'}
              </div>
            )}
          </div>
        )}
      </div>

      {showCreate && (
        <CreateModal
          templates={templates}
          onClose={() => setShowCreate(false)}
          onCreate={handleCreate}
          creating={createMut.isPending}
        />
      )}
      <RelatedPages
        links={[
          { to: '/intelligence', label: 'AI intelligence', hint: 'Model health and attribution', icon: Sparkles },
          { to: '/backtest', label: 'Backtest', hint: 'Test a research idea', icon: FlaskConical },
          { to: '/ai-strategy', label: 'AI strategy', hint: 'Turn research into a strategy', icon: Cpu },
          { to: '/correlation', label: 'Correlation', hint: 'Cross-asset relationships', icon: LineChart },
        ]}
      />

    </PageShell>
  );
};

export default ResearchPage;
