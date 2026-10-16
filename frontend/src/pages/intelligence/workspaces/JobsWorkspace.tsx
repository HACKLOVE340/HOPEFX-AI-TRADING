/**
 * Jobs — the governed job console (blueprint slice 1, extended by the kit slice).
 *
 * Two catalogues, deliberately kept apart, because they answer different questions
 * and only one of them is available:
 *
 *  - the CONTROL-PLANE kit catalogue (`/ai-core/jobs/kits`) says what may be
 *    PROPOSED and pinned: which approved kit implements a job type, the sha256 of
 *    the reviewable contract, the dataset it would read, and which release facts
 *    are still unverified. It contacts no runner, so it answers even when the
 *    runner is down — which is the only state this deployment has ever been in.
 *  - the RUNNER's own catalog (`/ai-core/jobs/catalog`) says what the live bounded
 *    gateway accepts. When it does not answer, the console says so and keeps the
 *    control-plane facts rather than blanking the page.
 *
 * The page never printed a kit before this: it printed `kit:unstated`, because the
 * platform genuinely did not know which code would run. The banner under the
 * submit form carries the same distinction the API does — dispatch is approved,
 * running is not, because no reviewed handler release exists yet.
 *
 * There is still no free-text field here that could become a shell, and no
 * client-side list of job types that could drift from the server's.
 *
 * The runner's answer is now typed at the API boundary (`AiCoreJobCatalog`), so
 * the console can no longer read a field that response does not carry. It was
 * reading `job_types` and `profiles`, which the runner has never sent: every job
 * type on this page came from the fallback branch and the runner's own kit list
 * was invisible. Job types now come from the kits the runner lists, and the
 * identity line prints the kit, the dataset, the fixed parameters and the handler
 * digest the server actually pinned.
 */
import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Ban, FileCheck2, Fingerprint, Play, RefreshCw, ShieldQuestion } from 'lucide-react';
import { aiCoreApi, type AiCoreJobCatalog } from '../../../hooks/useApi';
import { useStore } from '../../../store';
import { EmptyState } from '../../../components/EmptyState';
import { MiniSelect, StatusBadge, apiErrorDetail, label, panel, text } from '../console';
import type { Tone } from '../console';

type RunnerJob = {
  job_id?: string; id?: string; state?: string; status?: string; job_type?: string; profile?: string;
  created_at?: string; finished_at?: string | null; error?: string | null; result?: unknown; steps?: unknown[];
};

/** One declared input of a kit contract, as the contract file writes it. */
type KitInput = {
  type?: string; values?: Array<string | number>; default?: unknown; required?: boolean;
  consumed?: boolean; min?: number; max?: number; why?: string;
};
type KitVersion = {
  version?: string; control_plane_state?: string; handler_digest?: string | null;
  security_review?: string; revoked?: boolean; revocation_reason?: string | null; test_evidence?: unknown;
};
type ApprovedKit = {
  kit?: string; job_type?: string; title?: string; purpose?: string; effect_class?: string;
  contract?: string; contract_sha256?: string; dispatch_state?: string; run_state?: string;
  versions?: KitVersion[]; requirements?: { network?: string; credentials?: string; timeout_seconds?: number };
  inputs?: Record<string, KitInput>; refused_for_this_kit?: string[]; refused_input_classes?: string[];
  notes?: string;
};
type KitSnapshot = {
  dataset_ref?: string; file?: string; sha256?: string; rows?: number; first_row?: string;
  last_row?: string; derived?: boolean; is_default?: boolean;
};
type KitCatalogue = {
  count?: number; kits?: ApprovedKit[]; snapshots?: KitSnapshot[]; default_dataset_ref?: string;
  ceiling?: { environment?: string[]; network?: string[] }; generated_at?: string; note?: string;
  read_errors?: string[]; uncovered_job_types?: string[]; default_version?: string;
};
type RefusalRow = { reason?: string; detail?: string };
type UnverifiedRow = { item?: string; detail?: string };
type Verdict = {
  allowed?: boolean; runnable?: boolean; runnable_detail?: string;
  manifest?: Record<string, unknown>; refusals?: RefusalRow[]; unverified?: UnverifiedRow[];
};

const shortSha = (value: unknown): string => {
  const raw = text(value, '');
  return raw.length > 16 ? `${raw.slice(0, 16)}…` : raw || 'unrecorded';
};

const stateTone = (state: string): Tone => {
  const s = state.toLowerCase();
  if (s.includes('succeed') || s === 'done' || s === 'completed') return 'green';
  if (s.includes('fail') || s.includes('timeout')) return 'red';
  if (s.includes('cancel')) return 'muted';
  if (s.includes('run') || s.includes('queue') || s.includes('wait') || s.includes('start') || s.includes('pending')) return 'blue';
  return 'amber';
};

/** The refusal the RUNNER gave, printed as the server wrote it. */
function runnerUnavailable(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  return null;
}

/**
 * The named refusals out of a 409, or null when the error was something else.
 *
 * The verifier refuses by NAME — `execution_kit_sha256_mismatch`, not "invalid
 * request" — and that name is the actionable part, so it is rendered as its own
 * row rather than flattened into one sentence of JSON.
 */
function refusalRows(error: unknown): { message: string; refusals: RefusalRow[]; unverified: UnverifiedRow[] } | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (!detail || typeof detail !== 'object') return null;
  const record = detail as { message?: string; refusals?: RefusalRow[]; unverified?: UnverifiedRow[] };
  if (!Array.isArray(record.refusals)) return null;
  return {
    message: text(record.message, 'Refused by the approved-kit verifier.'),
    refusals: record.refusals,
    unverified: Array.isArray(record.unverified) ? record.unverified : [],
  };
}

// ── the kit catalogue and the selected kit ───────────────────────────────────

const KitList: React.FC<{ kits: ApprovedKit[]; selected: string; onSelect: (kit: string) => void }> = ({ kits, selected, onSelect }) => (
  <div style={{ display: 'grid', gap: 7 }}>
    {kits.map((kit) => {
      const isSelected = kit.kit === selected;
      return (
        <button
          key={kit.kit}
          type="button"
          onClick={() => onSelect(kit.kit ?? '')}
          aria-pressed={isSelected}
          style={{
            textAlign: 'left', display: 'grid', gap: 4, padding: 10, borderRadius: 8, cursor: 'pointer',
            border: `1px solid ${isSelected ? 'var(--link)' : 'var(--border)'}`,
            backgroundColor: isSelected ? 'var(--surface-hover)' : 'var(--surface)', color: 'var(--text)',
          }}
        >
          <span style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
            <strong style={{ fontSize: 'var(--fs-label)' }}>{text(kit.kit)}</strong>
            {/* Two badges, never one: a kit may be approved to be proposed and
                still have no reviewed handler release, and one green tick would
                be a claim the deployment cannot support. */}
            <span style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
              <StatusBadge status={kit.dispatch_state === 'approved' ? 'green' : 'amber'}>
                {text(kit.dispatch_state, 'unknown').replace(/_/g, ' ').toUpperCase()}
              </StatusBadge>
              <StatusBadge status={kit.run_state === 'released' ? 'green' : 'amber'}>
                RUN: {text(kit.run_state, 'unknown').replace(/_/g, ' ').toUpperCase()}
              </StatusBadge>
            </span>
          </span>
          <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
            {text(kit.effect_class, 'effect class unstated')}
          </span>
          <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
            contract {shortSha(kit.contract_sha256)}
          </span>
        </button>
      );
    })}
  </div>
);

const KitDetail: React.FC<{ kit: ApprovedKit }> = ({ kit }) => {
  const version = kit.versions?.[0];
  const inputs = Object.entries(kit.inputs ?? {});
  return <div style={{ display: 'grid', gap: 10 }}>
    <div>
      <div style={label}>{text(kit.job_type)} — what this kit takes</div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: '5px 0 0' }}>{text(kit.purpose)}</p>
    </div>
    <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '4px 12px', margin: 0, fontSize: 'var(--fs-micro)' }}>
      <dt style={{ color: 'var(--text-muted)' }}>contract</dt>
      <dd style={{ margin: 0, color: 'var(--text-dim)', wordBreak: 'break-all' }}>{text(kit.contract)}{' · '}{shortSha(kit.contract_sha256)}</dd>
      <dt style={{ color: 'var(--text-muted)' }}>version</dt>
      <dd style={{ margin: 0, color: 'var(--text-dim)' }}>{text(version?.version)}{' · '}{text(version?.control_plane_state)}</dd>
      <dt style={{ color: 'var(--text-muted)' }}>handler</dt>
      <dd style={{ margin: 0, color: 'var(--degraded)' }}>
        {version?.handler_digest ? shortSha(version.handler_digest) : 'no reviewed release — the runner will refuse to run an unpinned handler'}
      </dd>
      <dt style={{ color: 'var(--text-muted)' }}>security review</dt>
      <dd style={{ margin: 0, color: version?.security_review === 'reviewed' ? 'var(--ok)' : 'var(--degraded)' }}>{text(version?.security_review, 'not recorded')}</dd>
      <dt style={{ color: 'var(--text-muted)' }}>network</dt>
      <dd style={{ margin: 0, color: 'var(--text-dim)' }}>{text(kit.requirements?.network)}{' · credentials '}{text(kit.requirements?.credentials)}</dd>
    </dl>
    <div>
      <div style={label}>Declared inputs</div>
      <div style={{ display: 'grid', gap: 4, marginTop: 6 }}>
        {inputs.length === 0 && <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>No inputs are declared for this kit.</span>}
        {inputs.map(([name, declared]) => (
          <div key={name} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-micro)', borderBottom: '1px solid var(--border)', paddingBottom: 3 }}>
            <span style={{ color: 'var(--text)', fontWeight: 700 }}>
              {name}
              {declared.consumed === false && <span style={{ color: 'var(--text-faint)', fontWeight: 400 }}>{' · carried, unused'}</span>}
            </span>
            <span style={{ color: 'var(--text-muted)', textAlign: 'right' }}>
              {declared.type === 'enum' && Array.isArray(declared.values) ? declared.values.join(' | ') : text(declared.type)}
              {declared.default !== undefined && declared.default !== null ? ` · default ${String(declared.default)}` : ''}
              {declared.type === 'integer' && declared.max !== undefined ? ` · ${declared.min}–${declared.max}` : ''}
            </span>
          </div>
        ))}
      </div>
      <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', margin: '6px 0 0' }}>
        Every input is an enum, a bounded integer or a registry reference — never free text, so the parameter block cannot carry a command.
      </p>
    </div>
    {(kit.refused_for_this_kit?.length ?? 0) > 0 && <div>
      <div style={label}>This kit refuses</div>
      <ul style={{ margin: '5px 0 0', paddingLeft: 18, color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
        {(kit.refused_for_this_kit ?? []).map((line) => <li key={line}>{line}</li>)}
      </ul>
    </div>}
    {kit.notes && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', margin: 0 }}>{kit.notes}</p>}
  </div>;
};

/** The pinned identity tuple, rendered as the server wrote it. */
const PinnedManifest: React.FC<{ manifest: Record<string, unknown> }> = ({ manifest }) => {
  const rows: Array<[string, string]> = [
    ['job type', text(manifest.job_type)],
    ['execution kit', `${text(manifest.execution_kit)}@${text(manifest.execution_kit_version)}`],
    ['kit digest', shortSha(manifest.execution_kit_sha256)],
    ['chosen by', text(manifest.execution_kit_source).replace(/_/g, ' ')],
    ['dataset', `${text(manifest.dataset_ref)}${manifest.dataset_file ? ` (${text(manifest.dataset_file)})` : ''}`],
    ['dataset digest', shortSha(manifest.dataset_sha256)],
    ['rows', manifest.dataset_rows === undefined || manifest.dataset_rows === null ? 'not applicable' : String(manifest.dataset_rows)],
    ['strategy', text(manifest.strategy_ref, 'not pinned — the runner uses its own default')],
    ['environment', `${text(manifest.environment)} · network ${text(manifest.network)}`],
    ['approval ref', text(manifest.approval_ref)],
    ['expires', manifest.expires_at ? new Date(Number(manifest.expires_at) * 1000).toISOString().replace('T', ' ').slice(0, 19) + 'Z' : 'unrecorded'],
  ];
  return <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '4px 12px', margin: 0, fontSize: 'var(--fs-micro)' }}>
    {rows.map(([key, value]) => (
      <React.Fragment key={key}>
        <dt style={{ color: 'var(--text-muted)' }}>{key}</dt>
        <dd style={{ margin: 0, color: 'var(--text-dim)', wordBreak: 'break-all' }}>{value}</dd>
      </React.Fragment>
    ))}
  </dl>;
};

/**
 * Named refusals and unverified items render through one list.
 *
 * A refusal carries `reason` and an unverified item carries `item`; both are a
 * NAME plus a detail, and rendering them with the same component is what keeps a
 * reader from treating the second as a kind of failure. The union is written out
 * rather than widened with `as any`: the two field names are the API's, and a
 * silent widening would survive an API rename.
 */
const nameOf = (row: RefusalRow | UnverifiedRow): string => {
  const record = row as { reason?: string; item?: string };
  return text(record.reason ?? record.item);
};

const RefusalList: React.FC<{ title: string; tone: 'failed' | 'degraded'; rows: Array<RefusalRow | UnverifiedRow> }> = ({ title, tone, rows }) => (
  <div style={{ marginTop: 8 }}>
    <div style={{ ...label, color: tone === 'failed' ? 'var(--failed)' : 'var(--degraded)' }}>{title}</div>
    <ul style={{ margin: '5px 0 0', paddingLeft: 18, color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
      {rows.map((row, index) => (
        <li key={`${nameOf(row)}-${index}`} style={{ marginBottom: 3 }}>
          <code style={{ color: tone === 'failed' ? 'var(--failed)' : 'var(--degraded)' }}>{nameOf(row)}</code>
          {' — '}
          {text(row.detail, 'no detail recorded')}
        </li>
      ))}
    </ul>
  </div>
);

const JobsWorkspace: React.FC = () => {
  const queryClient = useQueryClient();
  const operatorId = useStore((s) => s.user?.id) ?? '';
  const [jobType, setJobType] = useState('');
  const [profile, setProfile] = useState('smoke');
  const [approvalRef, setApprovalRef] = useState('');
  const [outcome, setOutcome] = useState<{ kind: 'ok' | 'refused'; text: string } | null>(null);
  const [structured, setStructured] = useState<{ message: string; refusals: RefusalRow[]; unverified: UnverifiedRow[] } | null>(null);
  const [preview, setPreview] = useState<Verdict | null>(null);
  /** Jobs submitted from THIS browser in THIS session — no server list exists. */
  const [sessionJobs, setSessionJobs] = useState<string[]>([]);

  const kits = useQuery<KitCatalogue>({
    queryKey: ['ai-core', 'job-kits'],
    queryFn: async () => (await aiCoreApi.kitCatalog()).data,
    staleTime: 60_000,
  });

  const catalog = useQuery<AiCoreJobCatalog>({
    queryKey: ['ai-core', 'jobs-catalog'],
    queryFn: async () => (await aiCoreApi.jobCatalog()).data,
    retry: 1,
    staleTime: 60_000,
  });

  const approvedKits: ApprovedKit[] = useMemo(
    () => (Array.isArray(kits.data?.kits) ? kits.data?.kits ?? [] : []),
    [kits.data],
  );
  const defaultSnapshot = useMemo(() => {
    const wanted = kits.data?.default_dataset_ref;
    return (kits.data?.snapshots ?? []).find((entry) => entry.dataset_ref === wanted) ?? (kits.data?.snapshots ?? [])[0];
  }, [kits.data]);

  /**
   * Job types come from the CONTROL-PLANE catalogue, which answers without the
   * runner. The runner's own catalog is preferred when it does answer, because it
   * is the authority for what the live gateway accepts — and when the two differ
   * the difference is shown rather than resolved silently.
   */
  const runnerKits = catalog.data?.execution_kits ?? [];
  const runnerTypes: string[] = runnerKits.map((kit) => kit.job_type);
  const kitTypes = approvedKits.map((kit) => kit.job_type ?? '').filter((name) => name !== '');
  const typeOptions = runnerTypes.length ? runnerTypes : kitTypes;
  /** The three profiles the request contract defines. There is no profile field in
   *  the runner's catalogue, so this is the contract's own list, not a guess. */
  const profileOptions = ['smoke', 'standard', 'extended'];
  const selectedType = jobType || typeOptions[0] || '';
  const selectedKitEntry = runnerKits.find((kit) => kit.job_type === selectedType);
  const selectedKit = approvedKits.find((kit) => kit.job_type === selectedType) ?? approvedKits[0];

  const verify = useMutation({
    mutationFn: async () => (await aiCoreApi.verifyJob({
      job_type: selectedType as 'report',
      approval_ref: approvalRef,
      requested_by: operatorId,
      ...(profile ? { profile } : {}),
    })).data as Verdict,
    onSuccess: (data) => {
      setPreview(data);
      setStructured(null);
      setOutcome(null);
    },
    onError: (error: unknown) => setOutcome({ kind: 'refused', text: apiErrorDetail(error) }),
  });

  const submit = useMutation({
    mutationFn: async () => (await aiCoreApi.submitJob({
      job_type: selectedType as 'report',
      approval_ref: approvalRef,
      requested_by: operatorId,
      profile: profile as 'smoke',
    })).data,
    onSuccess: (data: unknown) => {
      const record = data as RunnerJob;
      const id = record.job_id ?? record.id;
      if (id) setSessionJobs((current) => [id, ...current.filter((entry) => entry !== id)].slice(0, 20));
      setOutcome({ kind: 'ok', text: `Accepted${id ? ` as ${id}` : ''} (${record.state ?? 'queued'}). It is polled below until it settles.` });
      setStructured(null);
      setApprovalRef('');
    },
    onError: (error: unknown) => {
      const rows = refusalRows(error);
      setStructured(rows);
      setOutcome({ kind: 'refused', text: rows ? rows.message : apiErrorDetail(error) });
    },
  });

  const cancel = useMutation({
    mutationFn: async (jobId: string) => (await aiCoreApi.cancelJob(jobId)).data,
    onSuccess: () => setOutcome({ kind: 'ok', text: 'Cancellation accepted by the runner.' }),
    onError: (error: unknown) => setOutcome({ kind: 'refused', text: apiErrorDetail(error) }),
  });

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Governed execution</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>Job console — catalog-defined, approval-referenced, kit-pinned</h2>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <StatusBadge status={kits.isError ? 'red' : kits.data ? 'green' : 'blue'}>
            CONTROL PLANE: {kits.isError ? 'UNAVAILABLE' : kits.data ? `${text(kits.data.count)} KITS` : 'LOADING'}
          </StatusBadge>
          <StatusBadge status={catalog.isError ? 'amber' : catalog.data ? 'green' : 'blue'}>
            RUNNER CATALOG: {catalog.isError ? 'UNAVAILABLE' : catalog.data ? 'MEASURED' : 'LOADING'}
          </StatusBadge>
        </div>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 860, marginBottom: 0 }}>
        A job cannot be described until the platform can name the kit that will run it. The control-plane catalogue below is
        the approved set: each kit's contract digest, the dataset it would read and the release facts that are <em>not</em>
        verified yet. Job types come from the runner&apos;s own catalogue when it answers, and from the approved kits when it
        does not — never from a list typed into this page.
        {catalog.data ? ` The runner lists ${catalog.data.execution_kits.length} execution kit${catalog.data.execution_kits.length === 1 ? '' : 's'} against trust root ${catalog.data.trust_root.allowlist_sha256.slice(0, 16)}${catalog.data.trust_root.runner_commit ? ` at commit ${catalog.data.trust_root.runner_commit.slice(0, 12)}` : ''}.` : ''}
      </p>
      {runnerUnavailable(catalog.error) && <p role="alert" style={{ marginTop: 10, marginBottom: 0, color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>
        Runner says: “{runnerUnavailable(catalog.error)}” — the bounded gateway is a separate service. Nothing above is lost:
        the kit identity, the dataset pin and the dry run all work without it, and a submission will be refused by the
        gateway rather than accepted here.
      </p>}
      {(kits.data?.read_errors?.length ?? 0) > 0 && <p role="alert" style={{ marginTop: 10, marginBottom: 0, color: 'var(--failed)', fontSize: 'var(--fs-label)' }}>
        A registry could not be read: {(kits.data?.read_errors ?? []).map((line) => text(line)).join(' · ')}. Unverifiable is not
        approved, so a submission would be refused.
      </p>}
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <div style={label}>Approved kits — the control plane&apos;s answer, without the runner</div>
        <button type="button" onClick={() => void queryClient.invalidateQueries({ queryKey: ['ai-core', 'job-kits'] })} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
          <RefreshCw size={12} /> Refresh kits
        </button>
      </div>
      {kits.isLoading && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', marginTop: 10, marginBottom: 0 }}>Reading the approved-kit catalogue…</p>}
      {kits.isError && <p role="alert" style={{ color: 'var(--failed)', fontSize: 'var(--fs-label)', marginTop: 10, marginBottom: 0 }}>{apiErrorDetail(kits.error)}</p>}
      {approvedKits.length > 0 && <div style={{ display: 'grid', gridTemplateColumns: 'minmax(220px, 300px) 1fr', gap: 16, marginTop: 12, alignItems: 'start' }}>
        <KitList kits={approvedKits} selected={selectedKit?.kit ?? ''} onSelect={(kit) => {
          const match = approvedKits.find((entry) => entry.kit === kit);
          if (match?.job_type) { setJobType(match.job_type); setPreview(null); }
        }} />
        {selectedKit && <KitDetail kit={selectedKit} />}
      </div>}
      <div style={{ marginTop: 12, display: 'grid', gap: 4, fontSize: 'var(--fs-micro)' }}>
        <span style={{ color: 'var(--text-muted)' }}>
          <Fingerprint size={12} style={{ verticalAlign: -2 }} /> Dispatch and run are separate states: a kit may be approved to be
          proposed and still have no reviewed handler release, in which case the runner refuses it and this page says so instead
          of showing one green badge for both.
        </span>
        {defaultSnapshot && <span style={{ color: 'var(--text-faint)' }}>
          Default dataset when nothing is pinned: <code>{text(defaultSnapshot.dataset_ref)}</code> — {text(defaultSnapshot.file)},{' '}
          {text(defaultSnapshot.rows)} rows {text(defaultSnapshot.first_row)} → {text(defaultSnapshot.last_row)}, sha256{' '}
          {shortSha(defaultSnapshot.sha256)}{defaultSnapshot.derived ? ' (a derived reconstruction)' : ' (raw history)'}.
        </span>}
        {(kits.data?.uncovered_job_types?.length ?? 0) > 0 && <span style={{ color: 'var(--degraded)' }}>
          Job types the runner implements with no approved kit: {(kits.data?.uncovered_job_types ?? []).join(', ')}.
        </span>}
      </div>
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={label}>Submit</div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end', marginTop: 10 }}>
        <MiniSelect label="Job type" value={selectedType || 'no catalog entry'} options={typeOptions.length ? typeOptions : [selectedType || 'no catalog entry']} onChange={(value) => { setJobType(value); setPreview(null); }} disabled={!typeOptions.length} />
        <MiniSelect label="Profile" value={profile} options={profileOptions.length ? profileOptions : [profile]} onChange={setProfile} disabled={!profileOptions.length} />
        <span style={{ display: 'flex', flexDirection: 'column', gap: 3, minWidth: 220 }}>
          <span style={label}>Approval reference</span>
          <input
            aria-label="Approval reference"
            value={approvalRef}
            onChange={(event) => setApprovalRef(event.target.value)}
            placeholder="e.g. APPR-2026-118"
            style={{ padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}
          />
        </span>
        <button
          type="button"
          disabled={!selectedType || !approvalRef.trim() || !operatorId || verify.isPending}
          onClick={() => verify.mutate()}
          style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '9px 14px', borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 900, cursor: 'pointer' }}
        >
          <FileCheck2 size={13} /> Verify (dry run)
        </button>
        <button
          type="button"
          disabled={!selectedType || !approvalRef.trim() || !operatorId || submit.isPending}
          onClick={() => submit.mutate()}
          style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '9px 14px', borderRadius: 7, border: 0, backgroundColor: selectedType && approvalRef.trim() && operatorId ? 'var(--link)' : 'var(--surface-hover)', color: selectedType && approvalRef.trim() && operatorId ? 'var(--accent-ink)' : 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 900, cursor: selectedType && approvalRef.trim() && operatorId ? 'pointer' : 'not-allowed' }}
        >
          <Play size={13} /> Submit job
        </button>
        <button type="button" onClick={() => void queryClient.invalidateQueries({ queryKey: ['ai-core', 'jobs-catalog'] })} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>
          <RefreshCw size={13} /> Refresh catalog
        </button>
      </div>
      {selectedKitEntry && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}>
        The runner would run {selectedKitEntry.kit_id}, reading {selectedKitEntry.snapshot_id}, with{' '}
        {Object.entries(selectedKitEntry.parameters).map(([key, value]) => `${key}=${value}`).join(', ') || 'no fixed parameters'} ·
        handler {selectedKitEntry.handler_sha256.slice(0, 16)}
      </p>}
      {!operatorId && <p style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)', marginBottom: 0 }}>No signed-in operator id is available, and the runner requires <code>requested_by</code> to be the operator who asked. Submission stays disabled rather than borrowing someone else&apos;s identity.</p>}
      {outcome && <p role={outcome.kind === 'refused' ? 'alert' : 'status'} style={{ marginTop: 12, marginBottom: 0, color: outcome.kind === 'refused' ? 'var(--failed)' : 'var(--ok)', fontSize: 'var(--fs-label)' }}>
        {outcome.kind === 'refused' ? 'Refused — printed verbatim: ' : ''}{outcome.text}
      </p>}
      {structured && <div style={{ marginTop: 8, padding: 10, border: '1px solid var(--border)', borderRadius: 8, backgroundColor: 'var(--surface)' }}>
        {structured.refusals.length > 0 && <RefusalList title="Refused by name" tone="failed" rows={structured.refusals} />}
        {structured.unverified.length > 0 && <RefusalList title="Carried, and not verified" tone="degraded" rows={structured.unverified} />}
      </div>}
      {preview && <div style={{ marginTop: 12, padding: 12, border: '1px solid var(--border)', borderRadius: 8, backgroundColor: 'var(--surface)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <span style={label}>What would be pinned</span>
          <span style={{ display: 'flex', gap: 8 }}>
            <StatusBadge status={preview.allowed ? 'green' : 'red'}>DISPATCH: {preview.allowed ? 'ALLOWED' : 'REFUSED'}</StatusBadge>
            <StatusBadge status={preview.runnable ? 'green' : 'amber'}>RUN: {preview.runnable ? 'RELEASED' : 'BLOCKED'}</StatusBadge>
          </span>
        </div>
        {preview.manifest && <div style={{ marginTop: 10 }}><PinnedManifest manifest={preview.manifest} /></div>}
        {preview.runnable_detail && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 8, marginBottom: 0 }}>{preview.runnable_detail}</p>}
        {(preview.refusals?.length ?? 0) > 0 && <RefusalList title="Refused by name" tone="failed" rows={preview.refusals ?? []} />}
        {(preview.unverified?.length ?? 0) > 0 && <RefusalList title="Not verified" tone="degraded" rows={preview.unverified ?? []} />}
      </div>}
      <p style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 12, marginBottom: 0 }}>
        <ShieldQuestion size={12} /> No shell, no model-written code: the runner accepts a fixed job type and a kit whose
        contract declares every input as an enum, a bounded integer or a registry reference. Executing an approved order
        remains additionally gated by the safety kernel, the live-trading gate and reconciliation — this console cannot
        bypass any of them, and the dry run sends nothing at all.
      </p>
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <div style={label}>Submitted from this browser (this session)</div>
        <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{sessionJobs.length} tracked · no server-side list endpoint exists, so this list is local</span>
      </div>
      {sessionJobs.length
        ? <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
          {sessionJobs.map((jobId) => <JobRow key={jobId} jobId={jobId} onCancel={(id) => cancel.mutate(id)} cancelling={cancel.isPending} />)}
        </div>
        : <EmptyState icon="·" title="No jobs submitted from this browser" description="Submit one above once an approval reference exists. Jobs started elsewhere are polled by their own surface." links={[]} />}
    </section>
  </div>;
};

/** One job's live state, straight from the runner. */
const JobRow: React.FC<{ jobId: string; onCancel: (id: string) => void; cancelling: boolean }> = ({ jobId, onCancel, cancelling }) => {
  const query = useQuery<RunnerJob>({
    queryKey: ['ai-core', 'job', jobId],
    queryFn: async () => (await aiCoreApi.getJob(jobId)).data,
    refetchInterval: (q) => {
      const state = String((q.state.data as RunnerJob | undefined)?.state ?? (q.state.data as RunnerJob | undefined)?.status ?? '').toLowerCase();
      return state.includes('succeed') || state.includes('fail') || state.includes('cancel') || state === 'done' ? false : 4_000;
    },
    retry: 1,
  });
  const job = query.data;
  const state = String(job?.state ?? job?.status ?? (query.isError ? 'unreachable' : 'loading'));
  const steps = Array.isArray(job?.steps) ? job?.steps?.length ?? 0 : 0;
  const cancellable = state.toLowerCase().includes('run') || state.toLowerCase().includes('queue') || state.toLowerCase().includes('wait') || state.toLowerCase().includes('pending');
  return <div style={{ padding: 11, border: '1px solid var(--border)', borderRadius: 8 }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
      <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>{jobId}</strong>
      <StatusBadge status={stateTone(state)}>{state.replace(/_/g, ' ').toUpperCase()}</StatusBadge>
    </div>
    <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginTop: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
      <span>type {job?.job_type ?? 'unrecorded'}</span>
      <span>profile {job?.profile ?? 'default'}</span>
      {steps > 0 && <span>{steps} steps reported</span>}
      {job?.created_at && <span>created {job.created_at.slice(0, 19).replace('T', ' ')}</span>}
      {job?.finished_at && <span>finished {job.finished_at.slice(0, 19).replace('T', ' ')}</span>}
    </div>
    {query.isError && <div style={{ marginTop: 6, color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>{apiErrorDetail(query.error)}</div>}
    {job?.error && <div style={{ marginTop: 6, color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>error: {job.error}</div>}
    {job?.result != null && <pre style={{ marginTop: 6, marginBottom: 0, padding: 8, overflowX: 'auto', backgroundColor: 'var(--surface)', borderRadius: 6, color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{JSON.stringify(job.result, null, 2).slice(0, 1200)}</pre>}
    {cancellable && <button type="button" onClick={() => onCancel(jobId)} disabled={cancelling} style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
      <Ban size={12} /> Cancel job
    </button>}
    {job?.result == null && !cancellable && !query.isError && <div style={{ marginTop: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>No result artifact returned yet.</div>}
  </div>;
};

export default JobsWorkspace;
