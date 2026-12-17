/**
 * Strategy Builder — no-code strategy creation from templates.
 *
 * Wires to the roadmap no-code router (template-driven):
 *   GET  /api/nocode/templates
 *   GET  /api/nocode/node-types
 *   POST /api/nocode/deploy   { template_id, parameters, symbol, timeframe }
 *
 * Pick a template, tune its parameters + symbol/timeframe, and deploy it as a
 * live dynamic strategy. The node-type catalogue is shown for reference.
 */
import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { nocodeApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { Rocket } from 'lucide-react';

interface Template {
  id: string; name: string; category?: string; description?: string;
  complexity?: string; parameters?: Record<string, number | string | boolean>;
}
interface NodeType { id: string; name: string; params?: string[] }
interface ActionOutcome {
  kind: 'success' | 'refusal' | 'error';
  message: string;
  code?: string;
  remedy: string[];
}

function deploymentOutcome(error: unknown): ActionOutcome {
  const response = (error as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = response?.data?.detail;
  const objectDetail = detail && typeof detail === 'object' ? detail as Record<string, unknown> : null;
  const message = typeof detail === 'string'
    ? detail
    : typeof objectDetail?.message === 'string'
      ? objectDetail.message
      : extractApiError(error, 'Deployment failed.');
  const remedy = Array.isArray(objectDetail?.remedy)
    ? objectDetail.remedy.filter((item): item is string => typeof item === 'string')
    : [];
  const status = response?.status;
  return {
    kind: status === 401 || status === 403 || status === 404 || status === 409 || status === 422 || Boolean(objectDetail?.error)
      ? 'refusal'
      : 'error',
    message,
    code: typeof objectDetail?.error === 'string' ? objectDetail.error : undefined,
    remedy,
  };
}

const SYMBOLS = ['XAUUSD', 'EURUSD', 'GBPUSD', 'USDJPY', 'BTCUSD', 'ETHUSD'];
const TIMEFRAMES = ['M5', 'M15', 'M30', 'H1', 'H4', 'D1'];
const COMPLEXITY_COLOR: Record<string, string> = { beginner: 'var(--gain)', intermediate: 'var(--warn)', advanced: 'var(--loss)' };

const StrategyBuilder: React.FC = () => {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [nodeTypes, setNodeTypes] = useState<Record<string, NodeType[]>>({});
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [nodeTypesErr, setNodeTypesErr] = useState('');

  const [selected, setSelected] = useState<Template | null>(null);
  const [params, setParams] = useState<Record<string, number | string | boolean>>({});
  const [symbol, setSymbol] = useState('XAUUSD');
  const [timeframe, setTimeframe] = useState('M15');
  const [deploying, setDeploying] = useState(false);
  const [deployOutcome, setDeployOutcome] = useState<ActionOutcome | null>(null);
  const [showCatalog, setShowCatalog] = useState(false);
  const mountedRef = useRef(true);

  const load = useCallback(async () => {
    setErr('');
    setNodeTypesErr('');
    setLoading(true);
    const [t, n] = await Promise.allSettled([nocodeApi.templates(), nocodeApi.nodeTypes()]);
    if (!mountedRef.current) return;
    if (t.status === 'fulfilled') setTemplates(t.value.data?.templates ?? []);
    else setErr(extractApiError(t.reason, 'Failed to load strategy templates.'));
    if (n.status === 'fulfilled') setNodeTypes(n.value.data?.node_types ?? {});
    else setNodeTypesErr(extractApiError(n.reason, 'Failed to load the node catalogue.'));
    setLoading(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    load();
    return () => { mountedRef.current = false; };
  }, [load]);

  const pick = (t: Template) => {
    setSelected(t);
    setParams({ ...(t.parameters ?? {}) });
    setDeployOutcome(null);
  };

  const deploy = async () => {
    if (!selected) return;
    setDeploying(true); setDeployOutcome(null);
    try {
      const r = await nocodeApi.deploy({ template_id: selected.id, parameters: params, symbol, timeframe });
      setDeployOutcome({
        kind: 'success',
        message: r.data?.message ?? `Deployed ${r.data?.strategy_name ?? selected.name}.`,
        remedy: [],
      });
    } catch (e) {
      setDeployOutcome(deploymentOutcome(e));
    } finally {
      if (mountedRef.current) setDeploying(false);
    }
  };

  const labelStyle: React.CSSProperties = { fontSize: 'var(--fs-small)', color: 'var(--text-dim)', display: 'block', marginBottom: 'var(--space-4)' };
  const inputStyle: React.CSSProperties = { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)', boxSizing: 'border-box' };

  return (
    <PageShell title="Strategy Builder" width="standard">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 'var(--space-8)', marginBottom: 'var(--space-16)' }}>

        <button onClick={() => setShowCatalog((v) => !v)} style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.35)', borderRadius: 7, color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
          {showCatalog ? 'Hide' : 'Show'} node catalogue
        </button>
      </div>

      {loading && <div style={{ color: 'var(--text-muted)', padding: 'var(--space-20)' }}>Loading templates…</div>}
      {!loading && err && (
        <div style={{ padding: '12px 16px', background: 'rgb(var(--loss-rgb) / 0.05)', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 'var(--space-16)' }}>
          <div>{err}</div>
          <button onClick={() => void load()} style={{ ...inputStyle, width: 'auto', marginTop: 10, cursor: 'pointer' }}>↻ Retry loading templates</button>
        </div>
      )}

      {showCatalog && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
          {nodeTypesErr && <div style={{ color: 'var(--loss)', marginBottom: 10 }}>{nodeTypesErr} <button onClick={() => void load()} style={{ ...inputStyle, width: 'auto', cursor: 'pointer' }}>↻ Retry node catalogue</button></div>}
          {Object.entries(nodeTypes).map(([group, items]) => (
            <div key={group} style={{ marginBottom: 'var(--space-10)' }}>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-6)' }}>{group.replace(/_/g, ' ')}</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-6)' }}>
                {items.map((it) => (
                  <span key={it.id} title={(it.params ?? []).join(', ')} style={{ fontSize: 'var(--fs-body)', padding: '3px 9px', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6 }}>{it.name}</span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 280px), 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
          {templates.length === 0 && !err && (
            <div style={{ color: 'var(--text-muted)', gridColumn: '1 / -1' }}>No templates available.</div>
          )}
          {templates.map((t) => (
            <button key={t.id} onClick={() => pick(t)} style={{ textAlign: 'left', cursor: 'pointer', background: selected?.id === t.id ? 'var(--raised)' : 'var(--raised)', border: `1px solid ${selected?.id === t.id ? 'var(--link)' : 'var(--border-strong)'}`, borderRadius: 10, padding: '14px 16px', color: 'inherit' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--space-8)' }}>
                <span style={{ fontWeight: 700 }}>{t.name}</span>
                {t.complexity && <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, textTransform: 'uppercase', color: COMPLEXITY_COLOR[t.complexity] ?? 'var(--text-dim)' }}>{t.complexity}</span>}
              </div>
              {t.category && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>{t.category}</div>}
              {t.description && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-6)' }}>{t.description}</div>}
            </button>
          ))}
        </div>
      )}

      {/* Configure & deploy the selected template */}
      {selected && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 'var(--space-20)' }}>
          <h2 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, margin: '0 0 14px' }}>Configure “{selected.name}”</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-14)' }}>
            <label>
              <span style={labelStyle}>Symbol</span>
              <select value={symbol} onChange={(e) => setSymbol(e.target.value)} style={inputStyle}>
                {SYMBOLS.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>
              <span style={labelStyle}>Timeframe</span>
              <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} style={inputStyle}>
                {TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
              </select>
            </label>
            {Object.entries(params).map(([key, val]) => (
              <label key={key}>
                <span id={`strategy-param-${key}-label`} style={labelStyle}>{key.replace(/_/g, ' ')}</span>
                <input
                  aria-labelledby={`strategy-param-${key}-label`}
                  value={String(val)}
                  type={typeof val === 'number' ? 'number' : 'text'}
                  step="any"
                  onChange={(e) => setParams((p) => ({ ...p, [key]: typeof val === 'number' ? Number(e.target.value) : e.target.value }))}
                  style={inputStyle}
                />
              </label>
            ))}
          </div>

          {deployOutcome && (
            <div style={{ padding: '10px 14px', background: deployOutcome.kind === 'success' ? 'rgb(var(--gain-rgb) / 0.05)' : 'rgb(var(--loss-rgb) / 0.05)', border: `1px solid ${deployOutcome.kind === 'success' ? 'var(--gain)' : 'var(--loss)'}`, borderRadius: 8, color: deployOutcome.kind === 'success' ? 'var(--gain)' : 'var(--loss)', marginBottom: 'var(--space-12)', fontSize: 'var(--fs-body)' }}>
              <strong>{deployOutcome.kind === 'success' ? 'Deployment succeeded' : deployOutcome.kind === 'refusal' ? 'Deployment refused' : 'Deployment failed'}</strong>
              <div>{deployOutcome.message}</div>
              {deployOutcome.code && <div style={{ fontSize: 'var(--fs-micro)', marginTop: 4 }}>Code: {deployOutcome.code}</div>}
              {deployOutcome.remedy.length > 0 && <ul style={{ margin: '6px 0 0 18px' }}>{deployOutcome.remedy.map((item) => <li key={item}>{item}</li>)}</ul>}
              {deployOutcome.kind === 'error' && <button onClick={() => void deploy()} style={{ ...inputStyle, width: 'auto', marginTop: 8, cursor: 'pointer' }}>↻ Retry deployment</button>}
            </div>
          )}

          <button onClick={deploy} disabled={deploying} style={{ padding: '10px 20px', background: deploying ? 'var(--accent-soft)' : 'var(--accent)', border: 'none', borderRadius: 8, color: 'var(--text)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: deploying ? 'default' : 'pointer' }}>
            {deploying ? 'Deploying…' : <><Rocket size={14} aria-hidden /> {deployOutcome?.kind === 'error' ? 'Retry Deployment' : 'Deploy Strategy'}</>}
          </button>
        </div>
      )}
    </PageShell>
  );
};

export default StrategyBuilder;
