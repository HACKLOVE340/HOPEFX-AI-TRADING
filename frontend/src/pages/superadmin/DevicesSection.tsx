// superadmin/DevicesSection.tsx
//
// The operative surface: what this deployment can actually do, and the control
// that does it.
//
// Everything on this page is a claim the backend made, rendered without
// improvement. Three rules shaped it, and each has a test:
//
//   * An unconfigured deployment says so, with the remedy. It does not render an
//     empty job list that looks like "nothing to do".
//   * A refusal is displayed as the refusal it is — which gate fired, why, and
//     the fact that nothing was sent. The submit control cannot be pressed
//     without an approval reference, because the backend refuses without one and
//     a button that always fails is worse than no button.
//   * A submitted job is not a finished one. `unknown` is shown as unknown, with
//     the sentence the dispatcher wrote, and never rounded to failed or done.

import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity, AlertTriangle, CheckCircle2, Cpu, FolderClock, PlayCircle, RefreshCw, ShieldQuestion, XCircle,
} from 'lucide-react';
import { devicesApi } from '../../hooks/useApi';
import type { DeviceActionRow, DeviceInventory, OperativeCatalog, OperativeRefusal } from '../../hooks/useApi';

/** The ledger's own shape, including the sentence that says what it is not. */
interface LedgerRow {
  adapter_id: string;
  operation: string;
  observed_total: number;
  completed: number;
  failed: number;
  unknown: number;
  refused: number;
  completion_rate?: number;
  state?: string;
  statement?: string;
  authorization_effect?: string;
}
interface LedgerSummary {
  operations_observed: number;
  operations: LedgerRow[];
  note: string;
}
import { usePolling } from '../../hooks/usePolling';
import { SectionCard, ActionBtn, Input, Select, KpiTile, ErrorState, LoadingRows, ConfirmDialog } from './ui';
import { ActionBanner } from '../../components/ActionBanner';
import { extractApiError } from '../../lib/utils';

/** How a state reads to an operator, and what colour it carries. */
const STATE_SHAPE: Record<string, { label: string; color: string; means: string }> = {
  proposed:      { label: 'Proposed',      color: 'var(--text-dim)', means: 'recorded, not sent' },
  authorized:    { label: 'Authorized',    color: 'var(--link)',     means: 'gates passed, not yet handed over' },
  sent:          { label: 'Sent',          color: 'var(--link)',     means: 'handed to the executor' },
  acknowledged:  { label: 'Acknowledged',  color: 'var(--warn)',     means: 'accepted; the outcome is still unobserved' },
  executing:     { label: 'Executing',     color: 'var(--warn)',     means: 'in progress' },
  completed:     { label: 'Completed',     color: 'var(--gain)',     means: 'an observation confirmed the effect' },
  failed:        { label: 'Failed',        color: 'var(--loss)',     means: 'the far side reported a failure' },
  unknown:       { label: 'Unknown',       color: 'var(--warn)',     means: 'nothing observed the result; it may have happened' },
};

const shapeOf = (state: string) => STATE_SHAPE[state] ?? { label: state, color: 'var(--text-dim)', means: 'unrecognised state' };

const CERTIFICATION: Record<string, { label: string; color: string }> = {
  hardware_verified:  { label: 'Proven on hardware',   color: 'var(--gain)' },
  service_verified:   { label: 'Proven against a live service', color: 'var(--gain)' },
  simulator_verified: { label: 'Simulator only',       color: 'var(--warn)' },
  spec_only:          { label: 'Documented only',       color: 'var(--text-dim)' },
};

const DevicesSection: React.FC = () => {
  const [inventory, setInventory] = useState<DeviceInventory | null>(null);
  const [catalog, setCatalog] = useState<OperativeCatalog | null>(null);
  const [actions, setActions] = useState<DeviceActionRow[]>([]);
  const [scope, setScope] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [jobType, setJobType] = useState('');
  const [approvalRef, setApprovalRef] = useState('');
  const [profile, setProfile] = useState('');
  const [arming, setArming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [banner, setBanner] = useState<{ message: string; ok: boolean } | null>(null);
  const [refusal, setRefusal] = useState<OperativeRefusal | null>(null);
  const [openAction, setOpenAction] = useState<string | null>(null);
  const [ledger, setLedger] = useState<LedgerSummary | null>(null);
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [cancelNote, setCancelNote] = useState('');

  const load = useCallback(async () => {
    try {
      const [inv, cat, acts, led] = await Promise.all([
        devicesApi.inventory(),
        devicesApi.operativeCatalog(),
        devicesApi.actions(25),
        devicesApi.ledger(),
      ]);
      setInventory(inv.data);
      setCatalog(cat.data);
      setActions(acts.data.actions ?? []);
      setScope(acts.data.scope ?? '');
      setLedger(led.data as LedgerSummary);
      setLoadError('');
    } catch (err: unknown) {
      setLoadError(extractApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  // The catalog is a live handshake and the action list moves; both are re-read
  // without the operator having to reload the page.
  usePolling(load, 30_000);

  const contractTypes = catalog?.job_types.declared_by_the_runner_contract ?? [];
  const liveTypes = catalog?.job_types.offered_by_the_live_runner;
  // The select offers what the *live* runner accepts when it has said, and falls
  // back to the contract's set only when no handshake has happened — never a
  // union, which would offer a value the runner will refuse.
  const offeredTypes = liveTypes && liveTypes.length > 0 ? liveTypes : contractTypes;

  const canSubmit = Boolean(catalog?.configured) && Boolean(jobType) && approvalRef.trim().length > 0;

  const submit = async () => {
    setArming(false);
    setSubmitting(true);
    setBanner(null);
    setRefusal(null);
    try {
      const res = await devicesApi.submitJob({
        job_type: jobType,
        approval_ref: approvalRef.trim(),
        ...(profile ? { profile } : {}),
      });
      const state = String(res.data?.state ?? '');
      const shape = shapeOf(state);
      setBanner({
        ok: state === 'completed',
        message: `${shape.label}: ${res.data?.statement ?? ''}`.trim(),
      });
      await load();
    } catch (err: unknown) {
      // The useful part of a 409/503 is the backend's own detail: which gate fired
      // and why. It is rendered as a refusal, not flattened to "request failed".
      const detail = (err as { response?: { data?: { detail?: OperativeRefusal } } })?.response?.data?.detail;
      if (detail && typeof detail === 'object') {
        setRefusal(detail);
        setBanner({ ok: false, message: 'Refused before anything was sent. The reason is below.' });
      } else {
        setBanner({ ok: false, message: extractApiError(err) });
      }
      await load();
    } finally {
      setSubmitting(false);
    }
  };

  const cancel = async (jobId: string) => {
    setCancelling(jobId);
    setCancelNote('');
    try {
      const res = await devicesApi.cancelJob(jobId);
      setCancelNote(String(res.data?.note ?? 'the runner was asked to stop the job'));
      await load();
    } catch (err: unknown) {
      setCancelNote(extractApiError(err));
    } finally {
      setCancelling(null);
    }
  };

  if (loading) return <LoadingRows rows={6} />;
  if (loadError) return <ErrorState message={loadError} onRetry={() => void load()} />;

  const counts = inventory?.counts ?? {};
  const open = openAction ? actions.find(a => a.action_id === openAction) : null;

  return (
    <div data-testid="devices-section">
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12, marginBottom: 18 }}>
        <KpiTile label="Adapters known"        value={counts.adapters ?? 0}          icon={<Cpu size={16} aria-hidden />}          accent="var(--link)" />
        <KpiTile label="Proven on hardware"    value={counts.proven_on_hardware ?? 0} icon={<CheckCircle2 size={16} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Proven against a service" value={counts.proven_against_a_service ?? 0} icon={<Activity size={16} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Simulator only"        value={counts.simulator_only ?? 0}    icon={<ShieldQuestion size={16} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="Documented only"       value={counts.documented_only ?? 0}   icon={<FolderClock size={16} aria-hidden />}  accent="var(--text-dim)" />
      </div>

      {/* ── What can be run right now ─────────────────────────────────────── */}
      <SectionCard
        title="Operate"
        subtitle="Work is submitted through the platform's own bounded job runner. Nothing here can trade."
        icon={<PlayCircle size={16} aria-hidden />}
      >
        {catalog?.configured ? (
          <>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18, marginBottom: 14, fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span>executor: <strong style={{ color: 'var(--text-strong)' }}>{catalog.executor}</strong></span>
              <span>runner version: <strong style={{ color: 'var(--text-strong)' }}>{catalog.runner_version ?? 'not reported'}</strong></span>
              <span>environment: <strong style={{ color: 'var(--text-strong)' }}>{catalog.environment}</strong></span>
              <span>network: <strong style={{ color: 'var(--text-strong)' }}>{catalog.network}</strong></span>
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 16, lineHeight: 1.6 }}>
              {catalog.approval_note}
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12, marginBottom: 14 }}>
              <Select
                label="Job type"
                value={jobType}
                onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setJobType(e.target.value)}
                options={[{ value: '', label: 'Choose a job…' }, ...offeredTypes.map(t => ({ value: t, label: t }))]}
              />
              <Input
                label="Approval reference (required)"
                value={approvalRef}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setApprovalRef(e.target.value)}
                placeholder="e.g. APR-2026-1013-001"
                aria-describedby="approval-hint"
              />
              <Select
                label="Profile"
                value={profile}
                onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setProfile(e.target.value)}
                options={[{ value: '', label: 'Runner default' }, { value: 'smoke', label: 'smoke' }, { value: 'standard', label: 'standard' }, { value: 'extended', label: 'extended' }]}
              />
            </div>
            <div id="approval-hint" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', marginBottom: 14 }}>
              The reference is what ties this run to the decision that authorized it. It is not a formality: without one
              the runner refuses, and this page will not invent one.
            </div>
            <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
              <ActionBtn
                label="Submit job"
                variant="primary"
                icon={<PlayCircle size={14} aria-hidden />}
                disabled={!canSubmit}
                loading={submitting}
                onClick={() => setArming(true)}
              />
              <ActionBtn label="Refresh" variant="ghost" icon={<RefreshCw size={14} aria-hidden />} onClick={() => void load()} />
              {!canSubmit && (
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                  {jobType ? 'an approval reference is required' : 'choose a job type to continue'}
                </span>
              )}
            </div>
          </>
        ) : (
          <div
            role="status"
            data-operative-state="not-configured"
            style={{
              background: 'color-mix(in srgb, var(--warn) 8%, var(--surface))', border: '1px solid var(--warn)', borderRadius: 10,
              padding: '14px 16px', fontSize: 'var(--fs-body)', color: 'var(--text-strong)', lineHeight: 1.6,
            }}
          >
            <strong>This deployment is not configured to operate.</strong>
            <div style={{ color: 'var(--text-dim)', marginTop: 6 }}>{catalog?.reason ?? 'no job runner is configured'}</div>
            {catalog?.remedy && <div style={{ color: 'var(--text-dim)', marginTop: 6 }}>{catalog.remedy}</div>}
          </div>
        )}

        {banner && (
          <div style={{ marginTop: 14 }}>
            <ActionBanner message={banner.message} ok={banner.ok} onDismiss={() => setBanner(null)} />
          </div>
        )}

        {refusal && (
          <div
            data-testid="operative-refusal"
            data-refusal={refusal.refusal ?? 'unknown'}
            style={{
              marginTop: 12, border: '1px solid var(--loss)', borderRadius: 10, padding: '12px 14px',
              background: 'color-mix(in srgb, var(--loss) 7%, var(--surface))', fontSize: 'var(--fs-body)', lineHeight: 1.6,
            }}
          >
            <div style={{ color: 'var(--text-strong)', fontWeight: 700, marginBottom: 6 }}>
              Refused: {refusal.refusal ?? 'unnamed'} · state {refusal.state ?? 'unknown'}
            </div>
            {(refusal.refusal_reasons ?? []).map((reason, i) => (
              <div key={i} style={{ color: 'var(--text-dim)' }}>{reason}</div>
            ))}
            {refusal.outcome?.notes && (
              <div style={{ color: 'var(--text-dim)', marginTop: 6 }}>{refusal.outcome.notes}</div>
            )}
          </div>
        )}
      </SectionCard>

      {/* ── What has been done ───────────────────────────────────────────── */}
      <SectionCard
        title="Actions taken"
        subtitle={scope || 'what this process has dispatched'}
        icon={<Activity size={16} aria-hidden />}
      >
        {actions.length === 0 ? (
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
            Nothing has been dispatched from this deployment since it started. An empty list here is not a claim that
            nothing has ever run — the runner keeps its own job records.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
              <caption style={{ textAlign: 'left', color: 'var(--text-dim)', paddingBottom: 8 }}>
                Newest first. Select a row to see the observations and artifacts it carries.
              </caption>
              <thead>
                <tr style={{ color: 'var(--text-dim)', textAlign: 'left' }}>
                  <th scope="col" style={{ padding: '6px 8px' }}>When</th>
                  <th scope="col" style={{ padding: '6px 8px' }}>Operation</th>
                  <th scope="col" style={{ padding: '6px 8px' }}>State</th>
                  <th scope="col" style={{ padding: '6px 8px' }}>Meaning</th>
                  <th scope="col" style={{ padding: '6px 8px' }}>Refusal</th>
                </tr>
              </thead>
              <tbody>
                {actions.map(a => {
                  const shape = shapeOf(a.state);
                  return (
                    <React.Fragment key={a.action_id}>
                      <tr
                        onClick={() => setOpenAction(openAction === a.action_id ? null : a.action_id)}
                        onKeyDown={(e: React.KeyboardEvent) => {
                          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpenAction(openAction === a.action_id ? null : a.action_id); }
                        }}
                        tabIndex={0}
                        role="button"
                        aria-expanded={openAction === a.action_id}
                        data-action-id={a.action_id}
                        style={{ borderTop: '1px solid var(--border)', cursor: 'pointer' }}
                      >
                        <td style={{ padding: '8px', whiteSpace: 'nowrap' }}>{a.proposed_at ? new Date(a.proposed_at).toLocaleTimeString() : '—'}</td>
                        <td style={{ padding: '8px' }}>{a.operation}</td>
                        <td style={{ padding: '8px', color: shape.color, fontWeight: 700 }}>{shape.label}</td>
                        <td style={{ padding: '8px', color: 'var(--text-dim)' }}>{shape.means}</td>
                        <td style={{ padding: '8px', color: a.refusal ? 'var(--loss)' : 'var(--text-dim)' }}>
                          {a.refusal ?? '—'}
                        </td>
                      </tr>
                      {openAction === a.action_id && (
                        <tr>
                          <td colSpan={5} style={{ padding: '10px 14px', background: 'var(--raised)', color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
                            <div style={{ marginBottom: 6 }}>
                              <strong style={{ color: 'var(--text-strong)' }}>{a.action_id}</strong> · {a.device_id}
                            </div>
                            {(a.refusal_reasons ?? []).map((r, i) => <div key={i}>refused: {r}</div>)}
                            {(a.observations ?? []).length === 0 && <div>No observation was recorded for this action.</div>}
                            {(a.observations ?? []).map((o, i) => (
                              <div key={i} data-observation={o.metric}>
                                observed {o.metric} = {String(o.value)} <span style={{ opacity: 0.7 }}>({o.source})</span>
                              </div>
                            ))}
                            <ol style={{ margin: '8px 0 0 18px' }}>
                              {(a.history ?? []).map((h, i) => (
                                <li key={i}>{new Date(h.at).toLocaleTimeString()} — {h.state}: {h.reason}</li>
                              ))}
                            </ol>
                            {/* Cancellation is offered only where a job is still in flight. It
                                asks the runner to stop; it does not withdraw anything already
                                produced, and the response says so. */}
                            {a.job_id && !['completed', 'failed', 'unknown'].includes(a.state) && (
                              <div style={{ marginTop: 8 }}>
                                <ActionBtn
                                  label={`Cancel job ${a.job_id}`}
                                  variant="ghost"
                                  size="sm"
                                  loading={cancelling === a.job_id}
                                  onClick={() => void cancel(String(a.job_id))}
                                />
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      {/* ── What is proven about each adapter ────────────────────────────── */}
      <SectionCard
        title="Adapters and their evidence"
        subtitle={inventory?.note}
        icon={<Cpu size={16} aria-hidden />}
      >
        <div style={{ display: 'grid', gap: 10 }}>
          {(inventory?.adapters ?? []).map(row => {
            const cert = CERTIFICATION[row.certification] ?? { label: row.certification, color: 'var(--text-dim)' };
            return (
              <details key={row.adapter_id} data-adapter={row.adapter_id} style={{ border: '1px solid var(--border)', borderRadius: 10, padding: '10px 14px' }}>
                <summary style={{ cursor: 'pointer', display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                  <strong style={{ color: 'var(--text-strong)' }}>{row.brand} {row.model}</strong>
                  <code style={{ color: 'var(--text-dim)' }}>{row.adapter_id}@{row.adapter_version}</code>
                  <span style={{ color: cert.color, fontWeight: 700 }}>{cert.label}</span>
                  <span style={{ color: 'var(--text-dim)' }}>
                    {row.operations.length} documented operation{row.operations.length === 1 ? '' : 's'}
                  </span>
                </summary>
                <div style={{ marginTop: 10, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.7 }}>
                  <div>transports: {row.transports.join(', ') || '—'} · regions: {row.regions.join(', ') || '—'}</div>
                  {row.firmware_proven.length > 0 && <div>proof covers: {row.firmware_proven.join(', ')}</div>}
                  {row.certification_evidence.length > 0 && <div>evidence: {row.certification_evidence.join('; ')}</div>}
                  {row.limitations.map((l, i) => (
                    <div key={i} style={{ color: 'var(--warn)' }}>
                      <AlertTriangle size={12} aria-hidden /> {l}
                    </div>
                  ))}
                  <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 8 }}>
                    <thead>
                      <tr style={{ textAlign: 'left' }}>
                        <th scope="col" style={{ padding: '4px 6px' }}>Operation</th>
                        <th scope="col" style={{ padding: '4px 6px' }}>Authority</th>
                        <th scope="col" style={{ padding: '4px 6px' }}>Needs an observation</th>
                        <th scope="col" style={{ padding: '4px 6px' }}>Required parameters</th>
                      </tr>
                    </thead>
                    <tbody>
                      {row.operations.map(op => (
                        <tr key={op.operation} style={{ borderTop: '1px solid var(--border)' }}>
                          <td style={{ padding: '4px 6px', color: 'var(--text-strong)' }}>{op.operation}</td>
                          <td style={{ padding: '4px 6px' }}>{op.authority}</td>
                          <td style={{ padding: '4px 6px' }}>{op.requires_observation_to_complete ? 'yes' : 'no'}</td>
                          <td style={{ padding: '4px 6px' }}>
                            {op.parameters.filter(p => p.required).map(p => p.name).join(', ') || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            );
          })}
        </div>
      </SectionCard>

      {/* ── What has actually been observed to work ─────────────────────── */}
      <SectionCard
        title="Operation record"
        subtitle="How operations have ended from this deployment. These rates describe past runs and authorize nothing."
        icon={<Activity size={16} aria-hidden />}
      >
        {!ledger || ledger.operations_observed === 0 ? (
          <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
            Nothing has been operated from this deployment yet. That is not a prediction that anything will
            fail; it is the absence of a record either way.
          </div>
        ) : (
          <>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
                <thead>
                  <tr style={{ color: 'var(--text-dim)', textAlign: 'left' }}>
                    <th scope="col" style={{ padding: '6px 8px' }}>Operation</th>
                    <th scope="col" style={{ padding: '6px 8px' }}>Runs</th>
                    <th scope="col" style={{ padding: '6px 8px' }}>Completed</th>
                    <th scope="col" style={{ padding: '6px 8px' }}>Failed</th>
                    <th scope="col" style={{ padding: '6px 8px' }}>Unresolved</th>
                    <th scope="col" style={{ padding: '6px 8px' }}>Refused</th>
                  </tr>
                </thead>
                <tbody>
                  {ledger.operations.map(op => (
                    <tr key={`${op.adapter_id}:${op.operation}`} style={{ borderTop: '1px solid var(--border)' }}>
                      <td style={{ padding: '8px' }}>
                        <div style={{ color: 'var(--text-strong)' }}>{op.operation}</div>
                        <code style={{ color: 'var(--text-dim)' }}>{op.adapter_id}</code>
                      </td>
                      <td style={{ padding: '8px' }}>{op.observed_total}</td>
                      <td style={{ padding: '8px', color: 'var(--gain)' }}>{op.completed}</td>
                      <td style={{ padding: '8px', color: op.failed ? 'var(--loss)' : 'var(--text-dim)' }}>{op.failed}</td>
                      <td style={{ padding: '8px', color: op.unknown ? 'var(--warn)' : 'var(--text-dim)' }}>{op.unknown}</td>
                      <td style={{ padding: '8px', color: 'var(--text-dim)' }}>{op.refused}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{ marginTop: 10, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6 }}>
              {ledger.note}
            </div>
            <div data-testid="ledger-authorization">
              {ledger.operations[0]?.authorization_effect ?? ''}
            </div>
          </>
        )}
        {cancelNote && (
          <div style={{ marginTop: 10 }} role="status">
            <ActionBanner message={cancelNote} ok={false} onDismiss={() => setCancelNote('')} />
          </div>
        )}
      </SectionCard>

      {arming && (
        <ConfirmDialog
          title="Submit this job?"
          message={`${jobType} will run on the platform's runner, in its paper environment, with the network disabled. It is traceable to approval ${approvalRef.trim()}, and it will appear in the action list below whether it succeeds, fails or ends unobserved.`}
          confirmLabel="Submit"
          variant="warning"
          onConfirm={() => void submit()}
          onCancel={() => setArming(false)}
        />
      )}

      {open && (
        <div style={{ display: 'none' }} aria-hidden>
          <XCircle size={1} />
        </div>
      )}
    </div>
  );
};

export default DevicesSection;
