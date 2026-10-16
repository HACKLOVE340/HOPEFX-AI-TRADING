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
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { extractApiError } from '../lib/utils';
import { Rocket } from 'lucide-react';

interface Template {
  id: string; name: string; category?: string; description?: string;
  complexity?: string; parameters?: Record<string, number | string | boolean>;
}
interface NodeType { id: string; name: string; params?: string[] }

const TIMEFRAMES = ['M5', 'M15', 'M30', 'H1', 'H4', 'D1'];
const COMPLEXITY_COLOR: Record<string, string> = { beginner: 'var(--gain)', intermediate: 'var(--warn)', advanced: 'var(--loss)' };

const StrategyBuilder: React.FC = () => {
  // A strategy can be built for any traded symbol; the picker reads the server
  // catalogue instead of a six-symbol literal.
  const st = useTradeableSymbols();
  const [templates, setTemplates] = useState<Template[]>([]);
  const [nodeTypes, setNodeTypes] = useState<Record<string, NodeType[]>>({});
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  const [selected, setSelected] = useState<Template | null>(null);
  const [params, setParams] = useState<Record<string, number | string | boolean>>({});
  const [symbol, setSymbol] = useState('XAUUSD');
  const [timeframe, setTimeframe] = useState('M15');
  const [deploying, setDeploying] = useState(false);
  const [deployMsg, setDeployMsg] = useState('');
  const [showCatalog, setShowCatalog] = useState(false);
  const mountedRef = useRef(true);

  const load = useCallback(async () => {
    setErr('');
    const [t, n] = await Promise.allSettled([nocodeApi.templates(), nocodeApi.nodeTypes()]);
    if (!mountedRef.current) return;
    if (t.status === 'fulfilled') setTemplates(t.value.data?.templates ?? []);
    else setErr(extractApiError(t.reason, 'Failed to load strategy templates.'));
    if (n.status === 'fulfilled') setNodeTypes(n.value.data?.node_types ?? {});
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
    setDeployMsg('');
  };

  const deploy = async () => {
    if (!selected) return;
    setDeploying(true); setDeployMsg('');
    try {
      const r = await nocodeApi.deploy({ template_id: selected.id, parameters: params, symbol, timeframe });
      setDeployMsg(r.data?.message ?? `Deployed ${r.data?.strategy_name ?? selected.name}.`);
    } catch (e) {
      setDeployMsg(extractApiError(e, 'Deployment failed.'));
    } finally {
      if (mountedRef.current) setDeploying(false);
    }
  };

  const labelStyle: React.CSSProperties = { fontSize: 12, color: 'var(--text-dim)', display: 'block', marginBottom: 4 };
  const inputStyle: React.CSSProperties = { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 13, boxSizing: 'border-box' };

  return (
    <PageShell title="Strategy Builder" width="standard">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 16 }}>

        <button onClick={() => setShowCatalog((v) => !v)} style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.12)', borderRadius: 7, color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
          {showCatalog ? 'Hide' : 'Show'} node catalogue
        </button>
      </div>

      {loading && <div style={{ color: 'var(--text-muted)', padding: 20 }}>Loading templates…</div>}
      {!loading && err && (
        <div style={{ padding: '12px 16px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 16 }}>{err}</div>
      )}

      {showCatalog && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 14, marginBottom: 20 }}>
          {Object.entries(nodeTypes).map(([group, items]) => (
            <div key={group} style={{ marginBottom: 10 }}>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>{group.replace(/_/g, ' ')}</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {items.map((it) => (
                  <span key={it.id} title={(it.params ?? []).join(', ')} style={{ fontSize: 'var(--fs-body)', padding: '3px 9px', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6 }}>{it.name}</span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 280px), 1fr))', gap: 12, marginBottom: 20 }}>
          {templates.length === 0 && !err && (
            <div style={{ color: 'var(--text-muted)' }}>No templates available.</div>
          )}
          {templates.map((t) => (
            <button key={t.id} onClick={() => pick(t)} style={{ textAlign: 'left', cursor: 'pointer', background: selected?.id === t.id ? 'var(--raised)' : 'var(--raised)', border: `1px solid ${selected?.id === t.id ? 'var(--link)' : 'var(--border-strong)'}`, borderRadius: 10, padding: '14px 16px', color: 'inherit' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ fontWeight: 700 }}>{t.name}</span>
                {t.complexity && <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, textTransform: 'uppercase', color: COMPLEXITY_COLOR[t.complexity] ?? 'var(--text-dim)' }}>{t.complexity}</span>}
              </div>
              {t.category && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>{t.category}</div>}
              {t.description && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 6 }}>{t.description}</div>}
            </button>
          ))}
        </div>
      )}

      {/* Configure & deploy the selected template */}
      {selected && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 20 }}>
          <h2 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, margin: '0 0 14px' }}>Configure “{selected.name}”</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12, marginBottom: 14 }}>
            <label>
              <span style={labelStyle}>Symbol</span>
              <select value={symbol} onChange={(e) => setSymbol(e.target.value)} style={inputStyle}>
                {st.symbols.map((r) => <option key={r.symbol} value={r.symbol}>{r.label}</option>)}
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

          {deployMsg && (
            <div style={{ padding: '10px 14px', background: 'var(--raised)', border: '1px solid var(--accent-edge)', borderRadius: 8, color: 'var(--link)', marginBottom: 12, fontSize: 'var(--fs-body)'}}>{deployMsg}</div>
          )}

          <button onClick={deploy} disabled={deploying} style={{ padding: '10px 20px', background: deploying ? 'var(--accent-soft)' : 'var(--accent)', border: 'none', borderRadius: 8, color: 'var(--text)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: deploying ? 'default' : 'pointer' }}>
            {deploying ? 'Deploying…' : <><Rocket size={14} aria-hidden /> Deploy Strategy</>}
          </button>
        </div>
      )}
    </PageShell>
  );
};

export default StrategyBuilder;
