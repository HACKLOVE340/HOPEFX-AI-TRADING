/**
 * ML-Ops Dashboard — continuous-learning pipeline status & controls.
 *
 * Wires to the roadmap MLOps router:
 *   GET  /api/mlops/health
 *   GET  /api/mlops/shadow
 *   GET  /api/mlops/retrain/history
 *   POST /api/mlops/retrain
 *   POST /api/mlops/promote/{id}
 * Admin/ops surface — gated at the route level.
 */
import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Sparkles, Radar, FlaskConical, Cpu, RefreshCw,
   Activity,
} from 'lucide-react';
import { mlOpsApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';

interface Health {
  running?: boolean; retraining_state?: string; can_retrain?: boolean;
  drift_history_count?: number; latest_drift?: { score?: number; drift_type?: string; is_drifted?: boolean } | null;
  shadow_models?: Record<string, unknown>;
}

const MLDashboard: React.FC = () => {
  const [health, setHealth] = useState<Health | null>(null);
  const [shadows, setShadows] = useState<Record<string, Record<string, unknown>>>({});
  const [history, setHistory] = useState<unknown[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [failedParts, setFailedParts] = useState<string[]>([]);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const mountedRef = useRef(true);

  const load = useCallback(async () => {
    setErr('');
    const [h, s, r] = await Promise.allSettled([mlOpsApi.health(), mlOpsApi.shadow(), mlOpsApi.retrainHistory()]);
    if (!mountedRef.current) return;

    // Each request is reported on its own. The banner used to require all three
    // to reject, so a dead health endpoint with shadow and history up produced
    // no banner at all — `health` stayed null and every health-derived tile
    // rendered a dash or "Stable" as though that were the answer.
    const failed: string[] = [];
    let firstReason: unknown = null;

    if (h.status === 'fulfilled') {
      setHealth(h.value.data ?? null);
    } else {
      // Clear rather than keep: stale values under a live-looking tile are the
      // thing to avoid. A dash is honest, the last known state is not.
      setHealth(null);
      failed.push('pipeline health');
      firstReason ??= h.reason;
    }

    if (s.status === 'fulfilled') {
      setShadows(s.value.data?.shadows ?? {});
    } else {
      setShadows({});
      failed.push('shadow deployments');
      firstReason ??= s.reason;
    }

    if (r.status === 'fulfilled') {
      setHistory(r.value.data?.history ?? []);
    } else {
      setHistory([]);
      failed.push('retrain history');
      firstReason ??= r.reason;
    }

    setFailedParts(failed);
    // Headline stays the server's message (or the stable fallback); the detail
    // line below names which parts are affected. Keeping them separate avoids
    // repeating the part list when the server had nothing to say.
    setErr(failed.length ? extractApiError(firstReason, 'Failed to load ML-Ops data.') : '');
    setLoading(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    load();
    return () => { mountedRef.current = false; };
  }, [load]);

  const retrain = async () => {
    setBusy('retrain'); setMsg('');
    try {
      const r = await mlOpsApi.triggerRetrain('manual (dashboard)');
      setMsg(r.data?.message ?? 'Retrain triggered.');
      await load();
    } catch (e) { setMsg(extractApiError(e, 'Retrain failed.')); }
    finally { if (mountedRef.current) setBusy(''); }
  };

  const promote = async (versionId: string) => {
    setBusy(`promote:${versionId}`); setMsg('');
    try {
      const r = await mlOpsApi.promote(versionId);
      setMsg(r.data?.message ?? 'Model promoted.');
      await load();
    } catch (e) { setMsg(extractApiError(e, 'Promotion failed.')); }
    finally { if (mountedRef.current) setBusy(''); }
  };

  /**
   * "Stable" has to be earned.
   *
   * This read `health?.latest_drift?.is_drifted ? 'Drifted' : 'Stable'` (with a
   * warning glyph on the drifted branch),
   * which reports Stable in two states where nothing is known:
   *
   *   - the request failed, so `health` is null and `?.` short-circuits — the
   *     page tells an operator drift is stable while unable to reach the
   *     pipeline at all;
   *   - the pipeline replied honestly with `drift_history_count: 0,
   *     latest_drift: null` (its current live state — no drift check has ever
   *     run) and the absence was rendered as a clean result.
   *
   * Absence of a drift signal is not absence of drift. Same failure the
   * inference engine's drift guard was just fixed for, on the surface an
   * operator actually reads.
   */
  const driftValue = (): string => {
    if (!health) return '—';
    if (health.latest_drift?.is_drifted) return 'Drifted';
    if (!health.drift_history_count) return 'No checks yet';
    return 'Stable';
  };

  const tiles = [
    { label: 'Pipeline', value: health?.running == null ? '—' : health.running ? 'Running' : 'Stopped' },
    { label: 'Retrain state', value: health?.retraining_state ?? '—' },
    { label: 'Drift checks', value: health?.drift_history_count != null ? String(health.drift_history_count) : '—' },
    { label: 'Drift', value: driftValue() },
  ];

  /*
   * On the standard shell.
   *
   * The page carried its own `maxWidth: 1100` and its own padding, which is the
   * twelfth width `PageShell` was built to replace; `wide` is the tier it now
   * shares with the other analytics pages. The icon moved from inside the h1 to
   * the shell's `icon` slot — the same icon, in the place every other page puts
   * it — and both buttons became `actions`. Nothing it displayed is gone.
   */
  const board = useLiveBoard({
    id: 'mlops',
    title: 'Pipeline board',
    sources: [
      { id: 'health', label: 'Pipeline health', endpoint: '/api/mlops/health' },
      { id: 'shadow', label: 'Shadow model', endpoint: '/api/mlops/shadow' },
      { id: 'retrains', label: 'Retrain history', endpoint: '/api/mlops/retrain/history' },
    ],
  });

  return (
    <PageShell reads={false}
      title="ML-Ops"
      icon={Cpu}
      width="wide"
      subtitle="Pipeline health, drift checks and retraining"
      /* Hand-picked, ahead of the derived links. These were rendered inside the
         body before the migration, which with PageShell's own footer on by
         default would have put two "Where to next" blocks on the page. */
      related={[
        { to: '/intelligence', label: 'AI intelligence', hint: 'Model health and attribution', icon: Sparkles },
        { to: '/observability', label: 'Engine monitor', hint: 'Live orchestrator panels', icon: Activity },
        { to: '/ab-testing', label: 'A/B testing', hint: 'Compare model versions', icon: FlaskConical },
        { to: '/signals', label: 'Signal feed', hint: 'What the model publishes', icon: Radar },
      ]}
      actions={(
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            onClick={load}
            aria-label="Refresh ML-Ops status"
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3.5 text-xs
                       font-bold text-[var(--link)] cursor-pointer transition-colors duration-150
                       hover:bg-[rgb(var(--info-rgb) / 0.25)] focus-visible:outline-none
                       focus-visible:ring-2 focus-visible:ring-sky-500"
            style={{ background: 'color-mix(in srgb, var(--info) 15%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.35)' }}
          >
            <RefreshCw size={13} strokeWidth={2} aria-hidden /> Refresh
          </button>
          <button onClick={retrain} disabled={busy === 'retrain' || health?.can_retrain === false}
            style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--gain) 14%, var(--surface))', border: '1px solid color-mix(in srgb, var(--gain) 14%, var(--surface))', borderRadius: 7, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: busy === 'retrain' ? 'default' : 'pointer', opacity: health?.can_retrain === false ? 0.5 : 1 }}>
            {busy === 'retrain' ? 'Retraining…' : 'Trigger Retrain'}
          </button>
        </div>
      )}
    >

      <PayloadWorkspace config={board} testId="mlops-workspace" height={210} />
      {msg && <div style={{ padding: '10px 14px', background: 'var(--raised)', border: '1px solid var(--accent-edge)', borderRadius: 8, color: 'var(--link)', marginBottom: 16 }}>{msg}</div>}
      {loading && <div style={{ color: 'var(--text-muted)', padding: 20 }}>Loading pipeline…</div>}
      {!loading && err && (
        <div style={{ padding: '12px 16px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 16 }}>
          <div style={{ fontWeight: 700, marginBottom: failedParts.length ? 4 : 0 }}>{err}</div>
          {/* Name the parts. A partial outage used to render no banner at all,
              and the tiles it fed simply went blank with no explanation. */}
          {failedParts.length > 0 && (
            <div style={{ fontSize: 'var(--fs-body)', opacity: 0.85 }}>
              Could not load: {failedParts.join(', ')}. Tiles below show “—” for anything unavailable.
            </div>
          )}
        </div>
      )}

      {!loading && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginBottom: 20 }}>
            {tiles.map((t) => (
              <div key={t.label} style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' }}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>{t.label}</div>
                <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700 }}>{t.value}</div>
              </div>
            ))}
          </div>

          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Shadow Models</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 12, marginBottom: 20 }}>
            {Object.keys(shadows).length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 8 }}>No shadow deployments.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {Object.entries(shadows).map(([id]) => (
                  <div key={id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, padding: '8px 10px', background: 'var(--surface)', borderRadius: 8 }}>
                    <span style={{ fontWeight: 600, fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>{id}</span>
                    <button onClick={() => promote(id)} disabled={busy === `promote:${id}`}
                      style={{ padding: '4px 12px', background: 'color-mix(in srgb, var(--gain) 14%, var(--surface))', border: '1px solid color-mix(in srgb, var(--gain) 14%, var(--surface))', borderRadius: 6, color: 'var(--gain)', fontSize: 'var(--fs-label)', fontWeight: 700, cursor: 'pointer' }}>
                      {busy === `promote:${id}` ? 'Promoting…' : 'Promote'}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Retrain / Promotion History</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 12 }}>
            {history.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 8 }}>No retrain history yet.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                {history.map((h, i) => (
                  <div key={i} style={{ padding: '6px 10px', background: 'var(--surface)', borderRadius: 6, fontSize: 'var(--fs-body)', fontFamily: 'monospace', color: 'var(--text-dim)', wordBreak: 'break-all' }}>
                    {typeof h === 'string' ? h : JSON.stringify(h)}
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </PageShell>
  );
};

export default MLDashboard;
