/**
 * Evals & calibration — the trust surface: how well does this AI actually do,
 * and does its stated confidence match its outcomes?
 *
 * Three things every other product hides, shown here from the server's own
 * numbers:
 *
 *  1. The **promotion gate**. A model cannot reach canary without an eval
 *     report. When none exists the server says `no_eval_report` and refuses —
 *     and this page prints that refusal rather than an empty chart that reads
 *     like a pass.
 *  2. **Calibration**. Stated confidence against measured outcome, per agent,
 *     with the server's own minimum sample (below which NO rate is reported,
 *     because a rate from three predictions is decoration).
 *  3. **The depth ladder**. The same argument at five lengths, with the server's
 *     invariant: the numbers, the counter-thesis and the falsifier survive every
 *     depth. A shorter version that drops them is a different argument, not a
 *     simpler one.
 *
 * Plus the presentation boundary: what the AI may show and say, and that it is
 * presentation only, with no background action.
 */
import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, Gauge, Layers3, Mic, ShieldCheck, TriangleAlert } from 'lucide-react';
import { aiCoreApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { Metric, StatusBadge, label, panel, text, tone } from '../console';

type Evals = {
  report?: unknown;
  promotion_allowed?: boolean;
  promotion_detail?: string;
  gate_target?: string;
};
type Calibration = {
  operator?: string;
  minimum_sample?: number;
  tolerance?: number;
  agents?: Record<string, unknown>;
  storage?: { status?: string; scope?: string; error?: string };
  note?: string;
};
type Depths = { depths?: string[]; invariant?: string };
type Presence = {
  speech?: { browser_native?: boolean; cloud_tts?: boolean; cloud_stt?: boolean; auto_start?: boolean };
  haptics?: { browser_vibrate?: boolean; opt_in?: boolean; reduced_motion_respected?: boolean };
  avatar?: { forms?: string[]; local_assets_only?: boolean; biometric_likeness?: boolean };
  boundary?: string;
};
type ReviewTasks = { tasks?: Array<Record<string, unknown>>; durable?: boolean };

const yesNo = (value: unknown): string => (value === true ? 'yes' : value === false ? 'no' : 'unmeasured');

const EvalsWorkspace: React.FC = () => {
  const evals = useQuery<Evals>({ queryKey: ['ai-core', 'evals'], queryFn: async () => (await aiCoreApi.evals()).data, retry: 1, staleTime: 120_000 });
  const calibration = useQuery<Calibration>({ queryKey: ['ai-core', 'self-calibration'], queryFn: async () => (await aiCoreApi.selfCalibration()).data, retry: 1, staleTime: 120_000 });
  const depths = useQuery<Depths>({ queryKey: ['ai-core', 'self-depths'], queryFn: async () => (await aiCoreApi.selfDepths()).data, retry: 1, staleTime: 600_000 });
  const presence = useQuery<Presence>({ queryKey: ['ai-core', 'presence-capabilities'], queryFn: async () => (await aiCoreApi.presenceCapabilities()).data, retry: 1, staleTime: 600_000 });
  const reviews = useQuery<ReviewTasks>({ queryKey: ['ai-core', 'review-tasks'], queryFn: async () => (await aiCoreApi.reviewTasks()).data, retry: 1, staleTime: 60_000 });

  const report = evals.data?.report;
  const hasReport = report !== null && report !== undefined;
  const agents = Object.entries(calibration.data?.agents ?? {});
  const storage = calibration.data?.storage;

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Governance</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>Evals, calibration and the promotion gate</h2>
        </div>
        <StatusBadge status={evals.isError ? 'red' : hasReport ? 'green' : 'amber'}>
          {evals.isError ? 'EVALS UNAVAILABLE' : hasReport ? 'AN EVAL REPORT EXISTS' : 'NO EVAL REPORT — PROMOTION REFUSED'}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 820, marginBottom: 0 }}>
        An AI that cannot state how it performs is asking to be trusted on its confidence alone. This page shows the
        evaluation state the server holds, the confidence-to-outcome record it has, and the depth ladder every answer is
        rendered through. Where the server has no evidence, the absence is named with the server’s own reason.
      </p>
    </section>

    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
      <Metric name="Promotion to canary" value={evals.data ? yesNo(evals.data.promotion_allowed) : 'Unavailable'} sub={text(evals.data?.promotion_detail, 'no detail returned')} status={evals.data?.promotion_allowed ? 'green' : evals.data ? 'amber' : 'muted'} />
      <Metric name="Gate target" value={text(evals.data?.gate_target, 'unstated')} sub="the stage this gate guards" status="blue" />
      <Metric name="Calibration minimum sample" value={calibration.data?.minimum_sample != null ? String(calibration.data.minimum_sample) : 'Unavailable'} sub="resolved predictions before a rate is reported" status="blue" />
      <Metric name="Tolerance" value={calibration.data?.tolerance != null ? String(calibration.data.tolerance) : 'Unavailable'} sub="allowed gap between stated and measured" status="blue" />
      <Metric name="Agents with a rate" value={String(agents.length)} sub="empty means nobody has enough resolved predictions" status={agents.length ? 'green' : 'muted'} />
    </div>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, ...label }}><Gauge size={13} /> The promotion gate, as the server answers it</div>
      {evals.isError
        ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The eval endpoint did not answer; nothing is claimed about promotion readiness.</p>
        : !evals.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
        : !hasReport
          ? <div role="status" style={{ marginTop: 10, padding: 12, border: '1px solid var(--degraded)', borderRadius: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--degraded)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>
              <TriangleAlert size={14} /> No evaluation report exists on this deployment
            </div>
            <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.55, margin: '7px 0 0' }}>
              The server’s own words: <em>{text(evals.data.promotion_detail, 'no detail')}</em>. Nothing here is a pass —
              promotion is refused because the evidence does not exist yet, which is the gate working, not a missing screen.
              Run the eval suite (Safe platform → evals) and this panel reports its numbers.
            </p>
          </div>
          : <div style={{ marginTop: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--ok)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>
              <ShieldCheck size={14} /> A report is present and {evals.data.promotion_allowed ? 'the gate permits promotion' : 'the gate still refuses promotion'}
            </div>
            <pre style={{ marginTop: 8, padding: 10, border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{text(report, 'the report is present but empty')}</pre>
          </div>}
    </section>

    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 12 }}>
      <section style={{ ...panel, padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, ...label }}><Activity size={13} /> Calibration — stated confidence against measured outcome</div>
        {calibration.isError
          ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The calibration endpoint did not answer.</p>
          : !calibration.data ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
          : <>
            {storage && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.55 }}>
              Store: <strong style={{ color: 'var(--text)' }}>{text(storage.status, 'unstated')}</strong> · scope {text(storage.scope, 'unstated')}
              {storage.error ? ` · ${text(storage.error)}` : ''}
              {storage.status === 'unconfigured' ? ' — with no durable store, calibration evidence does not survive a restart, and this page says so rather than showing an empty chart.' : ''}
            </p>}
            {agents.length === 0
              ? <EmptyState icon="·" title="No agent has enough resolved predictions" description={`The server reports a rate only after ${calibration.data.minimum_sample ?? 20} resolved predictions inside a confidence band. Until then no calibration figure is published — for anyone.`} links={[]} />
              : <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
                {agents.slice(0, 8).map(([agent, value]) => {
                  const record = (value ?? {}) as Record<string, unknown>;
                  const rate = record.observed_rate ?? record.rate ?? record.calibration;
                  return <div key={agent} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10 }}>
                      <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>{agent}</strong>
                      <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{rate != null ? `observed ${text(rate)}` : 'no rate reported'}</span>
                    </div>
                    <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 4, wordBreak: 'break-word' }}>{text(value, 'no record')}</div>
                  </div>;
                })}
              </div>}
            {calibration.data.note && <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}><em>{calibration.data.note}</em></p>}
          </>}
      </section>

      <section style={{ ...panel, padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, ...label }}><Layers3 size={13} /> The depth ladder</div>
        {!depths.data && !depths.isError
          ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={2} /></div>
          : depths.isError
            ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The depth endpoint did not answer.</p>
            : <>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10 }}>
                {(depths.data?.depths ?? []).map((depth, index) => <StatusBadge key={depth} status={index === 0 ? 'blue' : 'muted'}>{depth}</StatusBadge>)}
              </div>
              <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.6, marginTop: 10 }}>
                <strong style={{ color: 'var(--text)' }}>Invariant:</strong> {text(depths.data?.invariant, 'not stated')}
              </p>
              <div style={{ ...label, marginTop: 12 }}>Defensive review tasks</div>
              {!reviews.data && !reviews.isError
                ? <div style={{ marginTop: 8 }}><PanelSkeleton rows={2} /></div>
                : reviews.isError
                  ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The review-task endpoint did not answer.</p>
                  : (reviews.data?.tasks?.length ?? 0) === 0
                    ? <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
                      No review task is open{reviews.data?.durable === false ? ', and the store is process-local — a task does not survive a restart. That is the server’s own flag, not an assumption.' : '.'}
                    </p>
                    : <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>
                      {(reviews.data?.tasks ?? []).slice(0, 6).map((task, index) => <div key={String(task.id ?? index)} style={{ padding: 9, border: '1px solid var(--border)', borderRadius: 7, fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', wordBreak: 'break-word' }}>
                        <strong style={{ color: 'var(--text)' }}>{text(task.title, 'untitled')}</strong> · {text(task.status, 'no status')} · {text(task.source, 'no source')}
                      </div>)}
                    </div>}
            </>}
      </section>
    </div>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, ...label }}><Mic size={13} /> Presentation boundary — what the AI may show and say</div>
      {!presence.data && !presence.isError
        ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
        : presence.isError
          ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The presence endpoint did not answer.</p>
          : <>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
              <Metric name="Browser speech" value={yesNo(presence.data?.speech?.browser_native)} sub="recognition and synthesis in the browser" status={presence.data?.speech?.browser_native ? 'green' : 'muted'} />
              <Metric name="Cloud TTS / STT" value={`${yesNo(presence.data?.speech?.cloud_tts)} / ${yesNo(presence.data?.speech?.cloud_stt)}`} sub="a hosted voice provider is configured" status={presence.data?.speech?.cloud_tts || presence.data?.speech?.cloud_stt ? 'amber' : 'muted'} />
              <Metric name="Speaks without being asked" value={yesNo(presence.data?.speech?.auto_start)} sub="autoplay on load" status={presence.data?.speech?.auto_start ? 'amber' : 'green'} />
              <Metric name="Haptics" value={yesNo(presence.data?.haptics?.browser_vibrate)} sub={`opt-in ${yesNo(presence.data?.haptics?.opt_in)} · reduced motion respected ${yesNo(presence.data?.haptics?.reduced_motion_respected)}`} status="blue" />
              <Metric name="Resemblance to a person" value={yesNo(presence.data?.avatar?.biometric_likeness)} sub={`forms: ${(presence.data?.avatar?.forms ?? []).join(', ') || 'unstated'}`} status={presence.data?.avatar?.biometric_likeness ? 'amber' : 'green'} />
              <Metric name="Assets" value={presence.data?.avatar?.local_assets_only ? 'local only' : 'unstated'} sub="nothing is fetched for the avatar" status="blue" />
            </div>
            <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.6, marginTop: 12 }}>
              <strong style={{ color: 'var(--text)' }}>Server boundary:</strong> {text(presence.data?.boundary, 'not stated')} — no
              microphone is opened without an explicit gesture, and the avatar is a presentation layer with no authority of its own.
            </p>
          </>}
    </section>

    <p style={{ color: tone('muted').color as string, fontSize: 'var(--fs-micro)', margin: 0 }}>
      A rate without its sample size is decoration; a gate that is not measured is theatre. Both are named on this page
      rather than implied by a layout.
    </p>
  </div>;
};

export default EvalsWorkspace;
