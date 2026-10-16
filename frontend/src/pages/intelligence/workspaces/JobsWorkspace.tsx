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
import { aiCoreApi, type RunnerKitCatalog, type RunnerKitEntry } from '../../../hooks/useApi';
import { useStore } from '../../../store';
import { EmptyState } from '../../../components/EmptyState';
import { MiniSelect, StatusBadge, apiErrorDetail, label, panel, text } from '../console';
import type { Tone } from '../console';

type RunnerJob = {
  job_id?: string; id?: string; state?: string; status?: string; job_type?: string; profile?: string;
  created_at?: string | number; started_at?: number | null; finished_at?: number | null;
  error?: string | null; result?: unknown; steps?: unknown[];
  /** The runner's named stages. There is no percentage anywhere: the runner cannot
   *  know what fraction of a handler's work is done, and a bar that invented one
   *  would be the only dishonest thing on the page. */
  progress?: ProgressEvent[];
  artifacts?: ArtifactRow[];
  summary?: string | null;
  warnings?: string[];
  unavailable?: Array<{ section?: string; reason?: string }>;
  metric_values?: Record<string, unknown>;
  metrics?: Record<string, unknown>;
  kit?: string | null; kit_version?: string | null; handler_digest?: string | null;
  dataset_ref?: string | null; dataset_sha256?: string | null;
  requested_by?: string | null; approval_ref?: string | null;
  terminal?: boolean;
  cancellation_requested?: boolean;
};

/** One named stage of a job, as the runner recorded it. */
type ProgressEvent = { at?: number; stage?: string; message?: string };

/** One file the job produced. `sha256` is the runner's measurement, not the handler's. */
type ArtifactRow = { name?: string; kind?: string; sha256?: string; bytes?: number; media_type?: string };

/** One row of the runner's history — a summary, never the whole record. */
type JobSummary = {
  job_id?: string; job_type?: string; state?: string; state_counts?: never;
  terminal?: boolean; created_at?: number | string; started_at?: number | null; finished_at?: number | null;
  kit?: string | null; kit_version?: string | null; handler_digest?: string | null;
  dataset_ref?: string | null; dataset_sha256?: string | null;
  requested_by?: string | null; approval_ref?: string | null;
  summary?: string | null; error?: string | null;
  artifact_count?: number; progress_count?: number; warning_count?: number;
  unavailable_count?: number; cancellation_requested?: boolean;
};
type JobHistory = {
  jobs?: JobSummary[]; returned?: number; available?: number; scanned?: number;
  scan_truncated?: boolean; limit?: number; state_counts?: Record<string, number>;
};

/** How one artifact's bytes were checked here, in the browser. */
type Verification = { status: 'checking' | 'match' | 'mismatch' | 'unavailable' | 'refused'; detail: string };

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

  const catalog = useQuery<RunnerKitCatalog>({
    queryKey: ['ai-core', 'jobs-catalog'],
    queryFn: async () => (await aiCoreApi.jobCatalog()).data,
    retry: 1,
    staleTime: 60_000,
  });

  /**
   * The runner's history — what has actually executed, not what this tab remembers.
   *
   * The page used to say "no server-side list endpoint exists, so this list is
   * local", and that was true and was the defect: a job run from another session,
   * or from this one before a reload, was invisible in the only surface that claims
   * to show jobs. The runner keeps one record per job on disk, so the history comes
   * from the component that ran it. A failure here is reported as unavailable —
   * never as an empty list, because "nothing has ever run" and "I cannot ask" are
   * different facts.
   */
  const history = useQuery<JobHistory>({
    queryKey: ['ai-core', 'job-history'],
    queryFn: async () => (await aiCoreApi.listJobs()).data,
    retry: 1,
    refetchInterval: 15_000,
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
  // The runner's own catalogue lists kits, not job types: a kit IS the job type here,
  // which is why the two lists are compared rather than assumed equal.
  const runnerKits: RunnerKitEntry[] = Array.isArray(catalog.data?.kits) ? catalog.data.kits : [];
  const runnerTypes: string[] = runnerKits.map((kit) => text(kit.kit)).filter((name) => name !== '');
  const kitTypes = approvedKits.map((kit) => kit.job_type ?? '').filter((name) => name !== '');
  const typeOptions = runnerTypes.length ? runnerTypes : kitTypes;
  /** The three profiles the request contract defines. There is no profile field in
   *  the runner's catalogue, so this is the contract's own list, not a guess. */
  const profileOptions = ['smoke', 'standard', 'extended'];
  const selectedType = jobType || typeOptions[0] || '';
  const selectedKitEntry = runnerKits.find((kit) => kit.kit === selectedType);

  /**
   * What the runner's catalogue says about itself, built only from fields it sent.
   *
   * This replaced a template literal that read `execution_kits` and `trust_root`
   * from a response whose keys are `kits`, `authority`, `count` and `store`. The
   * first read threw `Cannot read properties of undefined (reading 'length')` and
   * the error boundary turned it into "Something went wrong" for the whole
   * workspace, which stayed hidden only because the unconfigured runner made that
   * branch unreachable. Nothing here may assume a field exists.
   */
  const catalogSummary = (() => {
    if (!catalog.data) return '';
    const kits = Array.isArray(catalog.data.kits) ? catalog.data.kits : [];
    const runnable = kits.reduce((total, kit) => total + (kit.runnable_versions?.length ?? 0), 0);
    const unreviewed = kits.filter((kit) => (kit.runnable_versions?.length ?? 0) === 0).length;
    return ` The runner lists ${kits.length} kit${kits.length === 1 ? '' : 's'} implementing ${runnable} runnable release${runnable === 1 ? '' : 's'}${unreviewed ? `, and ${unreviewed} with no reviewed release the gateway will run` : ''} — ${text(catalog.data.authority, "the bounded runner's own catalogue")}.`;
  })();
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
        {catalogSummary}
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
      {selectedKitEntry && (() => {
        // The runner's catalogue carries kits and their releases; it has never
        // carried `kit_id`, `snapshot_id`, `parameters` or `handler_sha256`, all of
        // which this line used to name. `runnable_versions` is the runner's own
        // answer to "which release would actually execute", so it is the one read.
        const release = (selectedKitEntry.runnable_versions ?? [])[0];
        const version = selectedKitEntry.versions.find((entry) => entry.version === release);
        return <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 10, marginBottom: 0 }}>
          The runner would run <strong>{text(selectedKitEntry.kit)}</strong>{release ? ` ${release}` : ''}
          {version
            ? <> · handler {shortSha(version.handler_digest)} · the bytes on disk{' '}
              <span style={{ color: version.handler_digest_agrees ? 'var(--ok)' : 'var(--failed)' }}>
                {version.handler_digest_agrees ? 'hash to that digest' : 'DO NOT hash to that digest'}
              </span>{' '}
              · security review {text(version.security_review, 'not recorded')}</>
            : <> · no release the gateway would run, so it would refuse this job</>}
        </p>;
      })()}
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
        <div style={label}>Executed by this runner — the server&apos;s record, newest first</div>
        <span style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          {history.data && <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
            {text(history.data.returned)} of {text(history.data.available)} job{history.data.available === 1 ? '' : 's'}
            {history.data.scan_truncated ? ' · the store is larger than a single scan, so this is a bounded view' : ''}
          </span>}
          <button type="button" onClick={() => void queryClient.invalidateQueries({ queryKey: ['ai-core', 'job-history'] })} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
            <RefreshCw size={12} /> Refresh history
          </button>
        </span>
      </div>
      {/* An unavailable history must not render as an empty one. The runner is a
          separate service; when it is down this section says so and keeps every
          control-plane fact above rather than blanking the page. */}
      {history.isError && <p role="alert" style={{ marginTop: 10, marginBottom: 0, color: 'var(--failed)', fontSize: 'var(--fs-label)' }}>
        The history is unavailable, not empty — the runner could not be asked: {apiErrorDetail(history.error)}
      </p>}
      {history.isLoading && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', marginTop: 10, marginBottom: 0 }}>Asking the runner what it has executed…</p>}
      {history.data && (history.data.jobs ?? []).length > 0 && <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
        {(history.data.jobs ?? []).map((job) => (
          <JobRow
            key={text(job.job_id)}
            jobId={text(job.job_id)}
            summary={job}
            submittedHere={sessionJobs.includes(text(job.job_id))}
            onCancel={(id) => cancel.mutate(id)}
            cancelling={cancel.isPending}
          />
        ))}
      </div>}
      {history.data && (history.data.jobs ?? []).length === 0 && <div style={{ marginTop: 12 }}>
        <EmptyState
          icon="·"
          title="This runner has not executed anything yet"
          description="The runner answered and its store is empty. Its record is one directory per job, so a job appears here the moment it is accepted — from this browser or from any other."
          links={[]}
        />
      </div>}
    </section>
  </div>;
};

/** Unix seconds or an ISO string, printed as one thing. */
const stamp = (value: unknown): string | null => {
  if (typeof value === 'number' && Number.isFinite(value) && value > 0) {
    return new Date(value * 1000).toISOString().replace('T', ' ').slice(0, 19) + 'Z';
  }
  if (typeof value === 'string' && value.length >= 19) return `${value.slice(0, 19).replace('T', ' ')}Z`;
  return null;
};

const elapsed = (from: unknown, to: unknown): string | null => {
  const start = typeof from === 'number' ? from : null;
  const end = typeof to === 'number' ? to : null;
  if (start === null || end === null || end < start) return null;
  return `${(end - start).toFixed(2)}s`;
};

/**
 * Hash bytes in the browser, so verifying an artifact is a measurement.
 *
 * `crypto.subtle` requires a secure context. When it is absent the console says it
 * could not verify rather than reporting a match it did not compute — the whole
 * value of this control is that it can fail.
 */
const sha256Hex = async (bytes: ArrayBuffer): Promise<string | null> => {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  const digest = await subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, '0')).join('');
};

/** One artifact, with the digest the runner measured and a verify that re-hashes it. */
const ArtifactLine: React.FC<{ jobId: string; artifact: ArtifactRow }> = ({ jobId, artifact }) => {
  const name = text(artifact.name, 'unnamed');
  const [verification, setVerification] = useState<Verification | null>(null);

  const verify = useMutation({
    mutationFn: async (): Promise<Verification> => {
      const response = await aiCoreApi.getJobArtifact(jobId, name);
      const sent = String(response.headers['x-artifact-sha256'] ?? '');
      const measured = await sha256Hex(response.data as ArrayBuffer);
      if (measured === null) {
        return {
          status: 'unavailable',
          detail: 'This browser has no crypto.subtle (the context is not secure), so the bytes were fetched but not hashed here. The runner’s own digest is shown above; the end-to-end test performs this comparison outside the browser.',
        };
      }
      return measured === sent
        ? { status: 'match', detail: `Re-hashed here: ${measured.slice(0, 16)}… — identical to the digest the runner measured when it wrote the file.` }
        : { status: 'mismatch', detail: `MISMATCH — this browser hashed ${measured.slice(0, 16)}… and the runner reported ${sent.slice(0, 16) || '(no digest)'}. Do not treat this artifact as evidence.` };
    },
    onSuccess: setVerification,
    onError: (error: unknown) => setVerification({ status: 'refused', detail: apiErrorDetail(error) }),
  });

  const status = verification?.status;
  const tone: Tone = status === 'match' ? 'green' : status === 'mismatch' || status === 'refused' ? 'red' : status === 'unavailable' ? 'amber' : 'blue';

  return <div style={{ borderTop: '1px solid var(--border)', paddingTop: 6, marginTop: 6 }}>
    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
      <span style={{ color: 'var(--text)', fontSize: 'var(--fs-micro)' }}>
        <strong>{name}</strong>
        <span style={{ color: 'var(--text-faint)' }}>{' · '}{text(artifact.kind, 'kind unstated')}{' · '}{text(artifact.bytes, 'size unstated')} bytes</span>
      </span>
      <span style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        {status && <StatusBadge status={tone}>{status === 'match' ? 'VERIFIED HERE' : status.toUpperCase()}</StatusBadge>}
        <button type="button" disabled={verify.isPending} onClick={() => verify.mutate()} style={{ display: 'flex', alignItems: 'center', gap: 5, padding: '4px 9px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
          <Fingerprint size={11} /> {verify.isPending ? 'Hashing…' : 'Verify bytes'}
        </button>
      </span>
    </div>
    <code style={{ display: 'block', marginTop: 4, color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', wordBreak: 'break-all' }}>
      runner-measured sha256 {text(artifact.sha256, 'unrecorded')}
    </code>
    {verification && <p style={{ margin: '5px 0 0', color: tone === 'green' ? 'var(--ok)' : tone === 'red' ? 'var(--failed)' : 'var(--degraded)', fontSize: 'var(--fs-micro)' }}>
      {verification.detail}
    </p>}
  </div>;
};

/**
 * One job in the history: identity, the named stages it reported, and what it produced.
 *
 * The summary from the listing is enough to draw the row, and the full record is
 * fetched only when the row is expanded. That is the shape the API has — a bounded
 * listing and an authoritative detail — and it is what keeps a long history from
 * being a megabyte of ledgers nobody opened.
 */
const JobRow: React.FC<{
  jobId: string;
  summary?: JobSummary;
  submittedHere?: boolean;
  onCancel: (id: string) => void;
  cancelling: boolean;
}> = ({ jobId, summary, submittedHere = false, onCancel, cancelling }) => {
  const [expanded, setExpanded] = useState(false);
  const query = useQuery<RunnerJob>({
    queryKey: ['ai-core', 'job', jobId],
    queryFn: async () => (await aiCoreApi.getJob(jobId)).data,
    enabled: expanded,
    refetchInterval: (q) => {
      const record = q.state.data as RunnerJob | undefined;
      if (record?.terminal) return false;
      const state = String(record?.state ?? record?.status ?? '').toLowerCase();
      return state.includes('succeed') || state.includes('fail') || state.includes('cancel') || state === 'done' ? false : 4_000;
    },
    retry: 1,
  });
  const job = query.data;
  const state = String(job?.state ?? summary?.state ?? (query.isError ? 'unreachable' : 'loading'));
  const live = String(summary?.state ?? job?.state ?? '').toLowerCase();
  const cancellable = !summary?.terminal && (live.includes('run') || live.includes('queue') || live.includes('wait') || live.includes('pending'));
  const ledger: ProgressEvent[] = Array.isArray(job?.progress) ? job.progress : [];
  const artifacts: ArtifactRow[] = Array.isArray(job?.artifacts) ? job.artifacts : [];
  const artifactCount = summary?.artifact_count ?? artifacts.length;
  const created = stamp(job?.created_at ?? summary?.created_at);
  const took = elapsed(job?.started_at ?? summary?.started_at, job?.finished_at ?? summary?.finished_at);

  return <div style={{ padding: 11, border: '1px solid var(--border)', borderRadius: 8, borderLeft: `3px solid ${summary?.terminal ? 'var(--border)' : 'var(--link)'}` }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
      <span style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <button type="button" aria-expanded={expanded} onClick={() => setExpanded((open) => !open)} style={{ padding: '3px 8px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
          {expanded ? 'Hide record' : 'Open record'}
        </button>
        <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)' }}>{jobId.slice(0, 8)}…</strong>
        <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>{text(summary?.job_type ?? job?.job_type, 'type unrecorded')}</span>
        {submittedHere && <StatusBadge status="blue">SUBMITTED FROM THIS BROWSER</StatusBadge>}
      </span>
      <StatusBadge status={stateTone(state)}>{state.replace(/_/g, ' ').toUpperCase()}</StatusBadge>
    </div>
    {/* The identity tuple, from the listing: which code ran, over which bytes, and
        whether it produced anything — readable without expanding the row. */}
    <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginTop: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
      <span>{(summary?.kit ?? job?.kit) ? `${text(summary?.kit ?? job?.kit)}@${text(summary?.kit_version ?? job?.kit_version, 'unversioned')}` : 'kit unstated'}</span>
      <span>handler {shortSha(summary?.handler_digest ?? job?.handler_digest)}</span>
      <span>{artifactCount} artifact{artifactCount === 1 ? '' : 's'}{!expanded && (summary?.progress_count ?? 0) > 0 ? ` · ${summary?.progress_count} stages` : ''}</span>
      {created && <span>created {created}</span>}
      {took && <span>took {took}</span>}
      {summary?.cancellation_requested && <span style={{ color: 'var(--degraded)' }}>cancellation was requested</span>}
    </div>
    {summary?.summary && <p style={{ margin: '6px 0 0', color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{summary.summary}</p>}
    {(summary?.error ?? job?.error) && <p style={{ margin: '6px 0 0', color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>{text(summary?.error ?? job?.error)}</p>}

    {expanded && query.isLoading && <p style={{ margin: '8px 0 0', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>Reading the record…</p>}
    {expanded && query.isError && <p role="alert" style={{ margin: '8px 0 0', color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>{apiErrorDetail(query.error)}</p>}

    {expanded && ledger.length > 0 && <div style={{ marginTop: 8 }}>
      <div style={label}>What it reported, in order</div>
      <ol style={{ margin: '5px 0 0', paddingLeft: 0, listStyle: 'none', display: 'grid', gap: 2 }}>
        {ledger.map((event, index) => (
          <li key={`${event.at}-${index}`} style={{ display: 'flex', gap: 8, fontSize: 'var(--fs-micro)', color: 'var(--text-dim)' }}>
            <span style={{ color: 'var(--text-faint)', minWidth: 62 }}>{text(event.at ?? '', '')}</span>
            <code style={{ color: 'var(--text-muted)', minWidth: 76 }}>{text(event.stage)}</code>
            <span>{text(event.message)}</span>
          </li>
        ))}
      </ol>
      <p style={{ margin: '5px 0 0', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
        Stages are named, and there is no percentage — the runner cannot know what fraction of a handler&apos;s work is done.
      </p>
    </div>}

    {expanded && artifacts.length > 0 && <div style={{ marginTop: 8 }}>
      <div style={label}>Artifacts — measured by the runner, verifiable here</div>
      {artifacts.map((artifact) => <ArtifactLine key={text(artifact.name)} jobId={jobId} artifact={artifact} />)}
    </div>}

    {expanded && Array.isArray(job?.warnings) && job.warnings.length > 0 && <div style={{ marginTop: 8 }}>
      <div style={{ ...label, color: 'var(--degraded)' }}>The handler&apos;s own warnings</div>
      <ul style={{ margin: '5px 0 0', paddingLeft: 18, color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
        {job.warnings.map((line) => <li key={line}>{line}</li>)}
      </ul>
    </div>}

    {expanded && Array.isArray(job?.unavailable) && job.unavailable.length > 0 && <div style={{ marginTop: 8 }}>
      <div style={label}>Measured and not available</div>
      <ul style={{ margin: '5px 0 0', paddingLeft: 18, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>
        {job.unavailable.map((row) => <li key={text(row.section)}>{text(row.section)} — {text(row.reason)}</li>)}
      </ul>
    </div>}

    {cancellable && <button type="button" onClick={() => onCancel(jobId)} disabled={cancelling} style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', border: '1px solid var(--border)', borderRadius: 6, backgroundColor: 'var(--surface)', color: 'var(--text)', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>
      <Ban size={12} /> Cancel job
    </button>}
  </div>;
};

export default JobsWorkspace;
