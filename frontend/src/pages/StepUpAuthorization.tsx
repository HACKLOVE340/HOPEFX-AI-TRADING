/**
 * StepUpAuthorization — prove the operator is present, for one named operation.
 *
 * Why this page exists. F-78 gave the platform a way to authorize its
 * highest-risk actions with a fresh proof of the person rather than a session
 * that merely *was* 2FA-verified: a challenge bound to one operation, answered
 * with face frames and the account's second factor, minting a single-use proof
 * the executing route spends. The backend shipped with six routes, a store, a
 * service, an emulated matcher and a runbook — and **no front end at all**:
 * `grep -rn "step-up/" --include="*.tsx" frontend/src` returned nothing. So the
 * mechanism authorized nothing in practice, and the owner's direction is
 * explicit that the superadmin is not to be blocked — the action must be
 * authorizable, not merely protected (F-84).
 *
 * What this page is, therefore, is the operator's side of that mechanism, in
 * the order the mechanism actually runs:
 *
 *   1. the deployment's policy *before* the attempt — mode (off/either/enforce),
 *      which matcher is configured, whether this account has a reference, and
 *      the exact refusal a proof would meet right now;
 *   2. enrolment (only where a matcher exists — a deployment with no matcher is
 *      told so, not offered a button that cannot work);
 *   3. a challenge bound to one named operation, showing the nonce and the
 *      binding hash the executing route will re-derive;
 *   4. answering it with frames and the account's second factor;
 *   5. the proof reference, single-use, with the operation it is bound to; and
 *   6. the per-attempt ledger — every factor, every outcome, every reason —
 *      which is what makes a refused biometric auditable rather than mysterious.
 *
 * Two things this page refuses to do:
 *
 *   * **It never describes itself as a production biometric.** The frames it
 *     captures are an 8×8 luminance downsample of the camera image — an
 *     *emulated* feature vector, which is what the emulated matcher consumes.
 *     When the deployment reports an emulated matcher, every place the proof or
 *     the matcher appears says so; and the browser-side emulated frame source
 *     (for hosts with no camera) is offered **only** when the deployment has
 *     already enabled the emulated path — the page cannot enable it.
 *   * **It never invents a reading.** A failed status call is an outage, shown
 *     as one; an unfetched ledger is empty-with-a-reason, not zero attempts; a
 *     refusal shows the checks that failed, by name, exactly as the backend
 *     named them.
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Fingerprint,
  KeyRound,
  RefreshCw,
  ScanFace,
  ShieldAlert,
  Terminal,
} from 'lucide-react';

import { api } from '../hooks/useApi';
import { useStore, selectUser } from '../store';
import { PageShell } from '../components/system/PageShell';
import { Badge, type BadgeVariant } from '../components/Badge';
import { ErrorBanner } from '../components/ErrorBanner';
import { Spinner } from '../components/Spinner';

// ── Types, mirroring the routes (api/superadmin/step_up.py, core/step_up.py) ──

type StepUpMode = 'off' | 'either' | 'enforce';

interface Matcher {
  name: string;
  version: string;
  kind: string;
}

interface StepUpStatus {
  mode: StepUpMode;
  modes: Record<StepUpMode, string>;
  factors_required: string[];
  matcher: Matcher;
  emulated_path_enabled: boolean;
  enrolled: boolean;
  enrolled_kind: string | null;
  enrolled_at: string | null;
  liveness: { min_frames: number };
  operator: string;
  /** `null` when a proof could be minted now; otherwise the refusal that would
   *  be raised, named by the backend rather than guessed here. */
  would_refuse_with: string | null;
}

interface Challenge {
  challenge_id: string;
  nonce: string;
  action: string;
  scope: string;
  parameters_hash: string;
  binding_hash: string;
  factors_required: string[];
  matcher: Matcher;
  liveness: { min_frames: number };
  issued_at: string;
  expires_at: string;
  ttl_seconds: number;
}

interface Proof {
  proof_id: string;
  action: string;
  scope: string;
  parameters_hash: string;
  binding_hash: string;
  factors: string[];
  matcher: string;
  matcher_kind: string;
  issued_at: string;
  expires_at: string;
}

interface Attempt {
  attempt_id: string;
  factor: string;
  outcome: string;
  reason: string;
  score: number | null;
  at: string;
}

interface Ledger {
  challenge_id: string;
  action: string;
  scope: string;
  factors_required: string[];
  issued_at: string;
  expires_at: string;
  challenge_consumed_at: string | null;
  attempts: Attempt[];
  // The route answers `null` when no proof exists for this challenge — measured
  // live, after this page crashed the whole card on it (F-84 verification): the
  // fixture had carried `{unknown: '…'}`, so the null shape had never been
  // rendered. The type says what the route sends, not what the fixture assumed.
  proof: Record<string, unknown> | null;
  attempts_recorded: number;
}

interface Intervention {
  intervention_id: string;
  state: string;
  actor: string;
  recorded_at: string;
  detail: Record<string, unknown>;
}

interface InterventionQueue {
  pending: Intervention[];
  pending_count: number;
  mode: string;
  action: string;
  note: string;
}

/** The refusal body `_refusal()` raises: every check that failed, named. */
interface RefusalBody {
  /** The checks the backend named. Empty means the *request* was refused, not a check. */
  failed_checks?: string[];
  /** A refusal that is not check-shaped — a validation refusal, a 4xx, a transport failure. */
  message?: string;
  detail?: Record<string, unknown>;
}

// ── The emulated feature extractor ──────────────────────────────────────────

const FEATURE_WIDTH = 8; // 8×8 luminance → 64 values, the emulated matcher's width

function vectorFromVideo(video: HTMLVideoElement): number[] {
  const canvas = document.createElement('canvas');
  canvas.width = FEATURE_WIDTH;
  canvas.height = FEATURE_WIDTH;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('this browser exposes no 2D canvas context');
  ctx.drawImage(video, 0, 0, FEATURE_WIDTH, FEATURE_WIDTH);
  const { data } = ctx.getImageData(0, 0, FEATURE_WIDTH, FEATURE_WIDTH);
  const out: number[] = [];
  for (let i = 0; i < data.length; i += 4) {
    // Rec. 601 luma, normalised to 0..1. `?? 0` is unreachable for a canvas read
    // (every pixel is RGBA by construction) and exists only because the typed
    // array's index signature says a slot may be absent; erring toward 0 would
    // silently darken a real frame, so the guard is on the read, not the write.
    const r = data[i] ?? 0;
    const g = data[i + 1] ?? 0;
    const b = data[i + 2] ?? 0;
    out.push((0.299 * r + 0.587 * g + 0.114 * b) / 255);
  }
  return out;
}

/** Frames captured from the device camera. Each frame is a fresh read. */
async function captureFromCamera(count: number): Promise<number[][]> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('this host exposes no camera (navigator.mediaDevices is unavailable), so no frames can be captured here');
  }
  const stream = await navigator.mediaDevices.getUserMedia({ video: true });
  try {
    const video = document.createElement('video');
    video.srcObject = stream;
    video.muted = true;
    await video.play();
    const frames: number[][] = [];
    for (let i = 0; i < count; i += 1) {
      // A distinct read per frame: liveness refuses repeats, and a screen-held
      // still image is what that check exists to catch.
      await new Promise((resolve) => setTimeout(resolve, 90));
      frames.push(vectorFromVideo(video));
    }
    return frames;
  } finally {
    stream.getTracks().forEach((track) => track.stop());
  }
}

/**
 * The labelled emulated frame source, for hosts with no camera.
 *
 * Available **only** when the deployment has already enabled the emulated path
 * (`HOPEFX_STEP_UP_EMULATED=1`), which the page reads from the backend and never
 * sets. The frames are noise around a fixed seed, so liveness's "frames differ"
 * check is met honestly by the source actually producing different frames — and
 * every proof minted from them is recorded by the backend as `matcher_kind:
 * emulated`, which is what the page shows next to the proof.
 */
function emulatedFrames(count: number): number[][] {
  const frames: number[][] = [];
  for (let f = 0; f < count; f += 1) {
    const frame: number[] = [];
    for (let i = 0; i < FEATURE_WIDTH * FEATURE_WIDTH; i += 1) {
      // Deterministic, per-frame varying: no Math.random, so a run is repeatable.
      frame.push(((Math.sin(i * 12.9898 + f * 7.233) * 43758.5453) % 1 + 1) % 1);
    }
    frames.push(frame);
  }
  return frames;
}

// ── Small presentational pieces ─────────────────────────────────────────────

const MODE_VARIANT: Record<StepUpMode, BadgeVariant> = {
  off: 'neutral',
  either: 'warning',
  enforce: 'success',
};

const OUTCOME_VARIANT: Record<string, BadgeVariant> = {
  passed: 'success',
  failed: 'danger',
  refused: 'danger',
  not_attempted: 'neutral',
};

const fmt = (value: string | null | undefined): string => {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
};

const Fact: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div style={styles.fact}>
    <div style={styles.factLabel}>{label}</div>
    <div style={styles.factValue}>{children}</div>
  </div>
);

const Card: React.FC<{ step: string; title: string; children: React.ReactNode; icon: React.ReactNode }> = ({
  step,
  title,
  icon,
  children,
}) => (
  <section style={styles.card} aria-label={title}>
    <div style={styles.cardHead}>
      <span style={styles.stepChip}>{step}</span>
      <span style={styles.cardIcon} aria-hidden>{icon}</span>
      <h2 style={styles.cardTitle}>{title}</h2>
    </div>
    <div style={styles.cardBody}>{children}</div>
  </section>
);

/** The refused checks, rendered as the backend named them. */
const RefusalList: React.FC<{ body: RefusalBody }> = ({ body }) => {
  const checks = body.failed_checks ?? [];
  // "Refused — 0 check(s) failed" was the first thing the live flow produced, on
  // a 400 that rejected the *request* before any factor was examined. It reads
  // as "nothing was wrong" about a refusal that was, in fact, complete. The two
  // shapes are different facts and are rendered as different sentences: a
  // verification that examined factors and failed some, versus a request that
  // was rejected before any check ran.
  return (
    <div style={styles.refusal} role="alert">
      <div style={styles.refusalHead}>
        <ShieldAlert size={14} aria-hidden />
        <strong>
          {checks.length > 0
            ? `Refused — ${checks.length} check(s) failed`
            : 'Refused — no check ran: the request itself was rejected'}
        </strong>
      </div>
      {body.message && <p style={styles.refusalReason}>{body.message}</p>}
      {checks.length > 0 && (
        <ul style={styles.refusalList}>
          {checks.map((check) => (
            <li key={check} style={styles.refusalItem}>
              <code style={styles.code}>{check.split(':')[0]}</code>
              {check.includes(':') ? <span> — {check.slice(check.indexOf(':') + 1).trim()}</span> : null}
            </li>
          ))}
        </ul>
      )}
      {checks.length === 0 && !body.message && (
        <p style={styles.refusalReason}>
          the backend refused without naming a check and without a sentence; nothing about this refusal is recorded here
        </p>
      )}
      {body.detail && Object.keys(body.detail).length > 0 && (
        <pre style={styles.pre}>{JSON.stringify(body.detail, null, 2)}</pre>
      )}
    </div>
  );
};

const CopyButton: React.FC<{ value: string; label: string }> = ({ value, label }) => {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      style={styles.smallButton}
      onClick={() => {
        void navigator.clipboard?.writeText(value);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
    >
      {copied ? 'copied' : label}
    </button>
  );
};

// ── Page ────────────────────────────────────────────────────────────────────

const StepUpAuthorization: React.FC = () => {
  const user = useStore(selectUser);
  const [status, setStatus] = useState<StepUpStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);

  const [queue, setQueue] = useState<InterventionQueue | null>(null);
  const [queueError, setQueueError] = useState<string | null>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<RefusalBody | null>(null);

  const [enrolNote, setEnrolNote] = useState<string | null>(null);

  const [interventionId, setInterventionId] = useState('');
  // Prefilled from the queue once it loads (`loadQueue`): the action an
  // intervention binds is the one the queue advertises, and the route refuses a
  // body that names a different one — a default that disagrees with the ledger
  // is a default that cannot work.
  const [action, setAction] = useState('');
  const [scope, setScope] = useState('');
  const [parameters, setParameters] = useState('');
  const [challenge, setChallenge] = useState<Challenge | null>(null);

  const [frames, setFrames] = useState<number[][]>([]);
  const [totp, setTotp] = useState('');
  const [proof, setProof] = useState<Proof | null>(null);
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [ledgerError, setLedgerError] = useState<string | null>(null);

  const [execution, setExecution] = useState<Record<string, unknown> | null>(null);

  const minFrames = status?.liveness.min_frames ?? 3;
  const emulatedMatcher = status?.matcher.kind === 'emulated';

  // ── Loads ────────────────────────────────────────────────────────────────

  const loadStatus = useCallback(async () => {
    setLoadingStatus(true);
    setStatusError(null);
    try {
      const { data } = await api.get<StepUpStatus>('/superadmin/step-up/status');
      setStatus(data);
    } catch (err) {
      setStatusError(describeError(err, 'the step-up policy could not be read'));
    } finally {
      setLoadingStatus(false);
    }
  }, []);

  const loadQueue = useCallback(async () => {
    setQueueError(null);
    try {
      const { data } = await api.get<InterventionQueue>('/superadmin/trading/interventions');
      setQueue(data);
      setAction((current) => current || data.action || '');
    } catch (err) {
      setQueueError(describeError(err, 'the intervention queue could not be read'));
    }
  }, []);

  const loadLedger = useCallback(async (challengeId: string) => {
    setLedgerError(null);
    try {
      const { data } = await api.get<Ledger>(`/superadmin/step-up/attempts/${challengeId}`);
      setLedger(data);
    } catch (err) {
      // A ledger that could not be read is not a challenge with no attempts.
      setLedger(null);
      setLedgerError(describeError(err, 'the attempt ledger could not be read'));
    }
  }, []);

  useEffect(() => {
    // Admins receive a bounded read-only landing surface. The actual Step-Up
    // API remains superadmin+2FA protected because its proof can authorize
    // superadmin trading interventions. Do not turn a UI visibility decision
    // into a privilege escalation.
    if (user?.role === 'admin') {
      setLoadingStatus(false);
      return;
    }
    void loadStatus();
    void loadQueue();
  }, [loadStatus, loadQueue, user?.role]);

  // ── Actions ──────────────────────────────────────────────────────────────

  const enrol = async () => {
    setBusy('enrol');
    setActionError(null);
    setEnrolNote(null);
    try {
      const captured = await captureFrames(1);
      const reference = captured[0];
      if (!reference) throw new Error('no frame could be captured, so nothing was enrolled');
      await api.post('/superadmin/step-up/enrol', { reference });
      setEnrolNote(`reference stored (${reference.length} values)`);
      await loadStatus();
    } catch (err) {
      setActionError(refusalFrom(err, 'the reference could not be enrolled'));
    } finally {
      setBusy(null);
    }
  };

  const requestChallenge = async () => {
    setBusy('challenge');
    setActionError(null);
    setProof(null);
    setLedger(null);
    setFrames([]);
    setTotp('');
    setExecution(null);
    try {
      // An intervention id is sent *instead of* parameters: the backend derives
      // the operation's binding from the intervention ledger — whichever action
      // the executing route will re-derive — and refuses a body that names a
      // different action than the ledger does. That refusal is the point.
      // The route derives an intervention's parameters from the ledger; without
      // an intervention id it requires the operation's own parameters, because a
      // challenge is bound to the exact operation and an operation with no
      // parameters is not one. Sending `{action, scope}` alone was refused 400
      // live, so the page now carries the parameters field.
      const body = interventionId.trim()
        ? { action: action.trim(), scope, intervention_id: interventionId.trim() }
        : { action: action.trim(), scope, parameters: parsedParameters.value };
      const { data } = await api.post<Challenge>('/superadmin/step-up/challenge', body);
      setChallenge(data);
      void loadLedger(data.challenge_id);
    } catch (err) {
      setChallenge(null);
      setActionError(refusalFrom(err, 'no challenge was issued'));
    } finally {
      setBusy(null);
    }
  };

  const captureFrames = async (count: number): Promise<number[][]> => {
    if (!status?.emulated_path_enabled) return captureFromCamera(count);
    // Camera first even when the emulated path is enabled; the emulated source
    // is only the fallback for a host that has none.
    try {
      return await captureFromCamera(count);
    } catch (err) {
      if (!status.emulated_path_enabled) throw err;
      return emulatedFrames(count);
    }
  };

  const captureIntoView = async () => {
    setBusy('capture');
    setActionError(null);
    try {
      setFrames(await captureFrames(minFrames));
    } catch (err) {
      setActionError(refusalFrom(err, 'no frames could be captured'));
    } finally {
      setBusy(null);
    }
  };

  const verify = async () => {
    if (!challenge) return;
    setBusy('verify');
    setActionError(null);
    try {
      const { data } = await api.post<{ verified: boolean; proof: Proof }>(
        `/superadmin/step-up/${challenge.challenge_id}/verify`,
        { nonce: challenge.nonce, frames, totp_code: totp || null },
      );
      setProof(data.proof);
      void loadLedger(challenge.challenge_id);
      void loadQueue();
    } catch (err) {
      setProof(null);
      setActionError(refusalFrom(err, 'the challenge was not verified'));
      void loadLedger(challenge.challenge_id);
    } finally {
      setBusy(null);
    }
  };

  const execute = async (row: Intervention) => {
    if (!proof) return;
    setBusy(`execute:${row.intervention_id}`);
    setActionError(null);
    setExecution(null);
    try {
      const { data } = await api.post(`/superadmin/trading/interventions/${row.intervention_id}/execute`, {
        step_up_proof: proof.proof_id,
      });
      setExecution(data as Record<string, unknown>);
      // A proof is spent once; re-minting is the operator's next deliberate act.
      setProof(null);
      void loadQueue();
      if (challenge) void loadLedger(challenge.challenge_id);
    } catch (err) {
      setActionError(refusalFrom(err, 'the operation was not executed'));
      void loadQueue();
    } finally {
      setBusy(null);
    }
  };

  // What the challenge will be bound to. An intervention id carries the
  // binding; without one the parameters are the binding, and the route says so
  // in as many words. Parsed here rather than at the API boundary so the page
  // can say *why* it is not asking, instead of discovering it in a 400.
  const parsedParameters = useMemo<{ value?: Record<string, unknown>; problem?: string }>(() => {
    const raw = parameters.trim();
    if (raw === '') return {};
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch (err) {
      return { problem: `the parameters are not valid JSON: ${(err as Error).message}` };
    }
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return { problem: 'the parameters must be a JSON object, not a list, a string or a number' };
    }
    if (Object.keys(parsed as Record<string, unknown>).length === 0) {
      return { problem: 'the parameters object is empty, and an empty operation is not one a challenge can bind' };
    }
    return { value: parsed as Record<string, unknown> };
  }, [parameters]);

  const bindingGiven = interventionId.trim() !== '' || parsedParameters.value !== undefined;
  // The scope is part of the binding digest (`authorization_binding_hash` covers
  // action, parameters, requester *and* scope), so a challenge cannot be issued
  // without one: the route answered `500 Internal server error` for exactly this,
  // live, before it was given a name. An intervention challenge derives the scope
  // from the ledger, so the field is only required on the free-form path.
  const scopeRequired = interventionId.trim() === '';
  const scopeGiven = !scopeRequired || scope.trim() !== '';
  const canChallenge = status
    ? status.mode !== 'off' && bindingGiven && action.trim() !== '' && scopeGiven
    : false;
  const challengeBlocker = !status || status.mode === 'off'
    ? null
    : !bindingGiven
      ? parsedParameters.problem
        ?? 'a challenge is bound to the exact operation: give an intervention id, or the operation’s parameters'
      : action.trim() === ''
        ? 'the action this challenge authorises is empty — an operation with no action is not one'
        : !scopeGiven
          ? 'the account the operation applies to is empty — the binding digest covers it, so a challenge without one is refused'
          : null;
  const readyToVerify = frames.length >= minFrames;

  // Three shapes reach this card and each says something different: a proof that
  // exists, a ledger that names the absence in words, and a ledger whose proof
  // field is null (the route's answer while no proof has been minted). `'x' in
  // null` threw and took the page with it, so the field is narrowed first —
  // never with `in` on a value that may be null.
  const ledgerProof = ledger && ledger.proof && typeof ledger.proof === 'object' ? ledger.proof : null;
  const ledgerProofId = ledgerProof && 'proof_id' in ledgerProof ? String(ledgerProof.proof_id) : null;
  const ledgerProofNote = ledgerProof && typeof (ledgerProof as { unknown?: unknown }).unknown === 'string'
    ? String((ledgerProof as { unknown: string }).unknown)
    : null;

  const factorChips = useMemo(
    () => (challenge?.factors_required ?? status?.factors_required ?? []).map((f) => (
      <Badge key={f} variant="info">{f}</Badge>
    )),
    [challenge, status],
  );

  const shell = {
    title: 'Step-Up Authorization',
    icon: Fingerprint,
    width: 'wide' as const,
    subtitle:
      'Prove the operator is present for one named operation — a challenge bound to that operation, answered with frames and the account\'s second factor, spent once',
  };

  if (user?.role === 'admin') {
    return (
      <PageShell {...shell}>
        <Card step="1" title="Limited administrator access" icon={<ShieldAlert size={16} />}>
          <p style={styles.prose}>
            Administrators can view this authorization area, but Step-Up proofs and
            intervention execution remain restricted to Superadmin accounts with
            verified two-factor authentication. No privileged Step-Up API calls are
            made from this read-only administrator view.
          </p>
          <div style={styles.warning} role="status">
            Superadmin authorization is required for challenge, verification, enrolment,
            and intervention operations.
          </div>
        </Card>
      </PageShell>
    );
  }

  if (loadingStatus && !status) {
    return (
      <PageShell {...shell}>
        <div style={styles.centre}><Spinner /></div>
      </PageShell>
    );
  }

  if (!status) {
    // An unreachable policy is an outage, not an empty policy: this is the same
    // rule the review surfaces follow, and here it is what stops the page from
    // telling an operator "no matcher is configured" when the truth is that
    // nobody answered.
    return (
      <PageShell {...shell}>
        <ErrorBanner message={statusError ?? 'the step-up policy is unavailable'} />
        <button type="button" onClick={() => void loadStatus()} style={styles.button}>
          <RefreshCw size={14} aria-hidden /> Try again
        </button>
      </PageShell>
    );
  }

  return (
    <PageShell {...shell}>
      {statusError && <ErrorBanner message={statusError} />}

      {/* 1 ── Policy ─────────────────────────────────────────────────────── */}
      <Card step="1" title="What this deployment would ask of you" icon={<KeyRound size={16} />}>
        <div style={styles.facts}>
          <Fact label="Mode">
            <Badge variant={MODE_VARIANT[status.mode]}>{status.mode}</Badge>
            <span style={styles.factNote}>{status.modes[status.mode]}</span>
          </Fact>
          <Fact label="Matcher">
            <span style={styles.mono}>{status.matcher.name}@{status.matcher.version}</span>{' '}
            <Badge variant={emulatedMatcher ? 'warning' : status.matcher.kind === 'unconfigured' ? 'danger' : 'success'}>
              {status.matcher.kind}
            </Badge>
            {emulatedMatcher && (
              <span style={styles.factNote}>
                emulated matcher — a proof minted here is emulated evidence, not a production biometric verification
              </span>
            )}
          </Fact>
          <Fact label="Factors required">{factorChips}</Fact>
          <Fact label="Liveness">
            at least <strong>{status.liveness.min_frames}</strong> distinct frames
          </Fact>
          <Fact label="Reference enrolled">
            {status.enrolled ? (
              <>
                <Badge variant="success">yes</Badge>{' '}
                <span style={styles.factNote}>{status.enrolled_kind} · {fmt(status.enrolled_at)}</span>
              </>
            ) : (
              <Badge variant="warning">no — enrol below before a proof can be minted</Badge>
            )}
          </Fact>
          <Fact label="Emulated path">
            {status.emulated_path_enabled ? (
              <Badge variant="warning">enabled by the deployment</Badge>
            ) : (
              <Badge variant="neutral">disabled</Badge>
            )}
          </Fact>
          <Fact label="Operator"><span style={styles.mono}>{status.operator}</span></Fact>
        </div>

        {status.would_refuse_with ? (
          <div style={styles.warning} role="status">
            <AlertTriangle size={14} aria-hidden /> A proof would be refused right now: {status.would_refuse_with}
          </div>
        ) : (
          <div style={styles.ok} role="status">
            <CheckCircle2 size={14} aria-hidden /> A proof can be minted for this account on this deployment.
          </div>
        )}
      </Card>

      {/* 2 ── Enrolment ──────────────────────────────────────────────────── */}
      <Card step="2" title="Enrol a reference" icon={<ScanFace size={16} />}>
        <p style={styles.prose}>
          Enrolment stores a reference vector for this account, against the matcher the deployment has configured. The
          browser downsamples the camera image to {FEATURE_WIDTH}×{FEATURE_WIDTH} luminance values
          {emulatedMatcher ? ' — an emulated feature vector, which is what the emulated matcher consumes' : ''}. Every
          attempt is recorded in the ledger below, including this one.
        </p>
        <div style={styles.row}>
          <button
            type="button"
            onClick={() => void enrol()}
            disabled={busy !== null || status.matcher.kind === 'unconfigured'}
            style={status.matcher.kind === 'unconfigured' ? styles.buttonDisabled : styles.button}
          >
            <Camera size={14} aria-hidden /> {busy === 'enrol' ? 'Capturing…' : status.enrolled ? 'Re-enrol from camera' : 'Enrol from camera'}
          </button>
          {status.matcher.kind === 'unconfigured' && (
            <span style={styles.factNote}>
              no face matcher is configured on this deployment, so there is nothing to enrol against — the step-up
              path would refuse. Configure a matcher, or set <code style={styles.code}>HOPEFX_STEP_UP_EMULATED=1</code>{' '}
              to exercise the flow for review (records it as emulated).
            </span>
          )}
        </div>
        {enrolNote && <div style={styles.ok} role="status">{enrolNote}</div>}
      </Card>

      {/* 3 ── Challenge ──────────────────────────────────────────────────── */}
      <Card step="3" title="Ask for a challenge bound to one operation" icon={<Fingerprint size={16} />}>
        <div style={styles.form}>
          <label style={styles.field}>
            <span style={styles.fieldLabel}>Intervention id</span>
            <input
              value={interventionId}
              onChange={(e) => setInterventionId(e.target.value)}
              placeholder="leave empty to bind only the action and scope"
              aria-label="intervention id"
              style={styles.input}
            />
          </label>
          <label style={styles.field}>
            <span style={styles.fieldLabel}>Action</span>
            <input
              value={action}
              onChange={(e) => setAction(e.target.value)}
              aria-label="action this challenge is bound to"
              style={styles.input}
            />
          </label>
          <label style={styles.field}>
            <span style={styles.fieldLabel}>
              Scope (account{scopeRequired ? '' : ', derived from the intervention if left empty'})
            </span>
            <input
              value={scope}
              onChange={(e) => setScope(e.target.value)}
              aria-label="scope (account), optional"
              style={styles.input}
            />
          </label>
          <label style={styles.field}>
            <span style={styles.fieldLabel}>Operation parameters (JSON object, required unless an intervention id is given)</span>
            <input
              value={parameters}
              onChange={(e) => setParameters(e.target.value)}
              placeholder='{"account_id": "…", "position_id": "…", "size": 0.5}'
              aria-label="operation parameters (JSON object)"
              style={{ ...styles.input, fontFamily: 'var(--font-mono, monospace)' }}
            />
          </label>
        </div>
        {parsedParameters.problem && (
          <div style={styles.warning} role="status">
            <AlertTriangle size={14} aria-hidden /> {parsedParameters.problem}
          </div>
        )}
        <p style={styles.prose}>
          With an intervention id, the operation's parameters are derived from the ledger — the same derivation the
          executing route performs — and a body naming a different action is refused. Without one, the operation's own
          parameters and the account the operation applies to must be given here: the binding digest covers both,
          and the route refuses a request that names neither. Nothing is sent until the binding is complete.
        </p>
        <button
          type="button"
          onClick={() => void requestChallenge()}
          disabled={busy !== null || !canChallenge}
          style={canChallenge ? styles.button : styles.buttonDisabled}
        >
          <Fingerprint size={14} aria-hidden /> {busy === 'challenge' ? 'Asking…' : 'Request a challenge'}
        </button>
        {!canChallenge && (status?.mode === 'off' || !status ? (
          <div style={styles.warning} role="status">
            <AlertTriangle size={14} aria-hidden /> This deployment is in <code style={styles.code}>off</code> mode: no
            challenge is issued and the action's dual-control approval is the authorization here.
          </div>
        ) : (
          <div style={styles.warning} role="status">
            <AlertTriangle size={14} aria-hidden /> No challenge is being asked for: {challengeBlocker}.
          </div>
        ))}

        {challenge && (
          <div style={styles.panel}>
            <div style={styles.facts}>
              <Fact label="Challenge"><span style={styles.mono}>{challenge.challenge_id}</span></Fact>
              <Fact label="Nonce (returned once)">
                <span style={styles.mono}>{challenge.nonce}</span> <CopyButton value={challenge.nonce} label="copy" />
              </Fact>
              <Fact label="Bound action"><span style={styles.mono}>{challenge.action}</span></Fact>
              <Fact label="Bound scope"><span style={styles.mono}>{challenge.scope || '—'}</span></Fact>
              <Fact label="Parameters hash">
                <span style={styles.mono}>{String(challenge.parameters_hash ?? '').slice(0, 24)}…</span>
              </Fact>
              <Fact label="Binding hash">
                <span style={styles.mono}>{String(challenge.binding_hash ?? '').slice(0, 24)}…</span>
              </Fact>
              <Fact label="Issued / expires">{fmt(challenge.issued_at)} → {fmt(challenge.expires_at)}</Fact>
              <Fact label="Factors">{factorChips}</Fact>
            </div>
          </div>
        )}
      </Card>

      {/* 4 ── Answer ─────────────────────────────────────────────────────── */}
      <Card step="4" title="Answer it: frames and the second factor" icon={<Camera size={16} />}>
        <p style={styles.prose}>
          At least <strong>{minFrames}</strong> distinct frames, then the account's own TOTP code — verified through the
          same service the login flow uses, never a second copy. The backend refuses
          {' '}<code style={styles.code}>liveness_not_demonstrated</code> for a single frame and
          {' '}<code style={styles.code}>frames_are_identical</code> for a repeated one.
        </p>
        <div style={styles.row}>
          <button type="button" onClick={() => void captureIntoView()} disabled={busy !== null || !challenge} style={styles.button}>
            <Camera size={14} aria-hidden /> {busy === 'capture' ? 'Capturing…' : `Capture ${minFrames} frames`}
          </button>
          <span style={styles.factNote}>
            {frames.length === 0
              ? 'no frames captured yet'
              : `${frames.length} frame(s) captured, ${frames.length >= minFrames ? 'minimum met' : `need ${minFrames - frames.length} more`}`}
          </span>
          {status.emulated_path_enabled && (
            <span style={styles.factNote}>
              this deployment enabled the emulated path, so a host with no camera falls back to a labelled emulated
              frame source; proofs it produces are recorded as <code style={styles.code}>emulated</code>
            </span>
          )}
        </div>
        <div style={styles.row}>
          <input
            value={totp}
            onChange={(e) => setTotp(e.target.value.replace(/\D/g, '').slice(0, 6))}
            placeholder="123456"
            aria-label="second factor code"
            style={{ ...styles.input, width: 120, fontFamily: 'var(--font-mono, monospace)' }}
          />
          <button
            type="button"
            onClick={() => void verify()}
            disabled={busy !== null || !challenge || !readyToVerify}
            style={challenge && readyToVerify ? styles.button : styles.buttonDisabled}
          >
            <CheckCircle2 size={14} aria-hidden /> {busy === 'verify' ? 'Verifying…' : 'Verify and mint the proof'}
          </button>
        </div>
        {actionError && <RefusalList body={actionError} />}
      </Card>

      {/* 5 ── The proof ──────────────────────────────────────────────────── */}
      {proof && (
        <Card step="5" title="The proof: single-use, bound to this operation" icon={<KeyRound size={16} />}>
          <div style={styles.facts}>
            <Fact label="Proof reference">
              <span style={styles.mono}>{proof.proof_id}</span> <CopyButton value={proof.proof_id} label="copy" />
            </Fact>
            <Fact label="Bound action"><span style={styles.mono}>{proof.action}</span></Fact>
            <Fact label="Bound scope"><span style={styles.mono}>{proof.scope || '—'}</span></Fact>
            <Fact label="Matcher">
              <span style={styles.mono}>{proof.matcher}</span>{' '}
              <Badge variant={proof.matcher_kind === 'emulated' ? 'warning' : 'success'}>{proof.matcher_kind}</Badge>
            </Fact>
            <Fact label="Factors passed">{proof.factors.map((f) => <Badge key={f} variant="success">{f}</Badge>)}</Fact>
            <Fact label="Issued / expires">{fmt(proof.issued_at)} → {fmt(proof.expires_at)}</Fact>
          </div>
          <p style={styles.prose}>
            Present it once: the executing route spends it against parameters it re-derives itself, so a proof is
            accepted only for the exact operation it was bound to.
          </p>
        </Card>
      )}

      {/* 6 ── Ledger ──────────────────────────────────────────────────────── */}
      <Card step="6" title="The attempt ledger" icon={<Terminal size={16} />}>
        {ledgerError && <ErrorBanner message={ledgerError} />}
        {!ledger && !ledgerError && (
          <p style={styles.prose}>
            No challenge has been answered in this session yet. An unread ledger is reported as unread, never as a
            challenge with zero attempts.
          </p>
        )}
        {ledger && (
          <>
            <div style={styles.facts}>
              <Fact label="Challenge"><span style={styles.mono}>{ledger.challenge_id}</span></Fact>
              <Fact label="Attempts recorded"><strong>{ledger.attempts_recorded}</strong></Fact>
              <Fact label="Consumed">{ledger.challenge_consumed_at ? fmt(ledger.challenge_consumed_at) : 'not yet'}</Fact>
              <Fact label="Proof">
                {ledgerProofId ? (
                  <span style={styles.mono}>{ledgerProofId}</span>
                ) : (
                  <span style={styles.factNote}>
                    {ledgerProofNote ?? 'the ledger holds no proof for this challenge'}
                  </span>
                )}
              </Fact>
            </div>
            {ledger.attempts.length === 0 ? (
              <p style={styles.prose}>The ledger holds no attempts for this challenge.</p>
            ) : (
              <table style={styles.table}>
                <thead>
                  <tr>
                    <th style={styles.th}>At</th>
                    <th style={styles.th}>Factor</th>
                    <th style={styles.th}>Outcome</th>
                    <th style={styles.th}>Reason</th>
                    <th style={styles.th}>Score</th>
                  </tr>
                </thead>
                <tbody>
                  {ledger.attempts.map((a) => (
                    <tr key={a.attempt_id}>
                      <td style={styles.td}>{fmt(a.at)}</td>
                      <td style={styles.td}><span style={styles.mono}>{a.factor}</span></td>
                      <td style={styles.td}>
                        <Badge variant={OUTCOME_VARIANT[a.outcome] ?? 'neutral'}>{a.outcome}</Badge>
                      </td>
                      <td style={{ ...styles.td, ...styles.why }}>{a.reason}</td>
                      <td style={styles.td}>{a.score === null ? '—' : a.score.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </Card>

      {/* 7 ── The operation itself ────────────────────────────────────────── */}
      <Card step="7" title="Spend it: the operation it authorizes" icon={<ShieldAlert size={16} />}>
        {queueError && <ErrorBanner message={queueError} />}
        {queue && (
          <>
            <div style={styles.facts}>
              <Fact label="Intervention mode"><Badge variant={queue.mode === 'off' ? 'neutral' : 'info'}>{queue.mode}</Badge></Fact>
              <Fact label="Pending"><strong>{queue.pending_count}</strong></Fact>
              <Fact label="Authorizing action"><span style={styles.mono}>{queue.action}</span></Fact>
            </div>
            <p style={styles.prose}>{queue.note}</p>
            {queue.pending.length === 0 ? (
              <p style={styles.prose}>
                No intervention is waiting for a decision. A request is made by one operator and, depending on this
                deployment's mode, authorized either by a second operator's approval or by a proof from the operator
                executing.
              </p>
            ) : (
              <table style={styles.table}>
                <thead>
                  <tr>
                    <th style={styles.th}>Intervention</th>
                    <th style={styles.th}>State</th>
                    <th style={styles.th}>Account</th>
                    <th style={styles.th}>Position</th>
                    <th style={styles.th}>Requested by</th>
                    <th style={styles.th}>Requested at</th>
                    <th style={styles.th}>Authorize</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.pending.map((row) => {
                    const detail = row.detail ?? {};
                    const executable = row.state === 'approved';
                    return (
                      <tr key={row.intervention_id}>
                        <td style={styles.td}><span style={styles.mono}>{row.intervention_id}</span></td>
                        <td style={styles.td}>
                          <Badge variant={executable ? 'success' : 'warning'}>{row.state}</Badge>
                        </td>
                        <td style={styles.td}>{String(detail.account_user_id ?? '—')}</td>
                        <td style={styles.td}>{String(detail.position_id ?? '—')}</td>
                        <td style={styles.td}>{row.actor}</td>
                        <td style={styles.td}>{fmt(row.recorded_at)}</td>
                        <td style={styles.td}>
                          <button
                            type="button"
                            onClick={() => void execute(row)}
                            disabled={busy !== null || !proof || !executable}
                            style={proof && executable ? styles.smallButton : styles.buttonDisabled}
                            title={
                              !proof
                                ? 'mint a proof first — the execute route refuses without an approval or a valid proof'
                                : !executable
                                  ? `only an approved intervention can be executed; this one is ${row.state}`
                                  : 'execute with the proof above'
                            }
                          >
                            {busy === `execute:${row.intervention_id}` ? 'Executing…' : 'Execute with proof'}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
            {execution && (
              <div style={styles.panel}>
                <pre style={styles.pre}>{JSON.stringify(execution, null, 2)}</pre>
                <p style={styles.factNote}>
                  A broker acknowledgement is not the outcome: <code style={styles.code}>observed_closed</code> is a
                  read-back of the book, and <code style={styles.code}>null</code> with{' '}
                  <code style={styles.code}>state: unknown</code> means the close was sent and whether it landed is
                  unmeasured.
                </p>
              </div>
            )}
          </>
        )}
      </Card>
    </PageShell>
  );
};

// ── Error shaping ───────────────────────────────────────────────────────────

function describeError(err: unknown, fallback: string): string {
  const errObj = err as { response?: { status?: number; data?: { detail?: unknown } }; message?: string };
  const detail = errObj?.response?.data?.detail;
  if (typeof detail === 'string') return `${fallback} — HTTP ${errObj.response?.status ?? '?'}: ${detail}`;
  if (detail && typeof detail === 'object') {
    return `${fallback} — HTTP ${errObj.response?.status ?? '?'}: ${JSON.stringify(detail)}`;
  }
  // The fallback names *what* could not be read; the transport's own words follow
  // it. Without that, a connection failure rendered as "network down" and the
  // operator could not tell which of the page's reads had failed.
  return errObj?.message ? `${fallback} — ${errObj.message}` : fallback;
}

/**
 * A refusal keeps its structure: the backend answers a failed step-up with
 * `{failed_checks: [...], detail: {...}}` at HTTP 403, and collapsing that into a
 * sentence would lose the one thing that makes it auditable.
 */
function refusalFrom(err: unknown, fallback: string): RefusalBody {
  const errObj = err as { response?: { data?: { detail?: unknown } } };
  const detail = errObj?.response?.data?.detail;
  if (detail && typeof detail === 'object' && Array.isArray((detail as RefusalBody).failed_checks)) {
    return detail as RefusalBody;
  }
  return { failed_checks: [], message: describeError(err, fallback) };
}

// ── Styles ──────────────────────────────────────────────────────────────────

const styles: Record<string, React.CSSProperties> = {
  centre: { display: 'flex', justifyContent: 'center', padding: 48 },
  card: {
    border: '1px solid var(--border)',
    borderRadius: 10,
    background: 'var(--surface)',
    marginBottom: 14,
    overflow: 'hidden',
  },
  cardHead: {
    display: 'flex',
    alignItems: 'center',
    gap: 9,
    padding: '10px 14px',
    borderBottom: '1px solid var(--border)',
    background: 'var(--raised)',
  },
  stepChip: {
    fontSize: 'var(--fs-label)',
    fontWeight: 800,
    letterSpacing: '0.04em',
    color: 'var(--text-faint)',
    border: '1px solid var(--border-strong, var(--border))',
    borderRadius: 5,
    padding: '1px 6px',
  },
  cardIcon: { color: 'var(--accent, var(--text))', display: 'inline-flex' },
  cardTitle: { margin: 0, fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)' },
  cardBody: { padding: '12px 14px' },
  facts: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 },
  fact: { minWidth: 0 },
  factLabel: {
    fontSize: 'var(--fs-label)',
    textTransform: 'uppercase',
    letterSpacing: '0.06em',
    color: 'var(--text-faint)',
    marginBottom: 3,
  },
  factValue: { display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', color: 'var(--text)', fontSize: 'var(--fs-body, 13px)' },
  factNote: { color: 'var(--text-muted, var(--text))', fontSize: 'var(--fs-body)', lineHeight: 1.45 },
  prose: { color: 'var(--text-muted, var(--text))', fontSize: 'var(--fs-body)', lineHeight: 1.55, margin: '4px 0 10px' },
  mono: { fontFamily: 'var(--font-mono, monospace)', fontSize: 'var(--fs-label)', overflowWrap: 'anywhere' },
  code: {
    fontFamily: 'var(--font-mono, monospace)',
    fontSize: 'var(--fs-label)',
    background: 'color-mix(in srgb, var(--text-dim) 12%, var(--surface))',
    border: '1px solid var(--border)',
    borderRadius: 4,
    padding: '0 4px',
  },
  row: { display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: 8 },
  form: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 },
  field: { display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 },
  fieldLabel: { fontSize: 'var(--fs-label)', textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-faint)' },
  input: {
    background: 'var(--sunken)',
    border: '1px solid var(--border-strong, var(--border))',
    borderRadius: 6,
    color: 'var(--text)',
    padding: '7px 9px',
    fontSize: 'var(--fs-body)',
    width: '100%',
    minWidth: 0,
  },
  button: {
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
    padding: '7px 13px',
    background: 'var(--accent-soft, rgba(127,127,127,0.15))',
    border: '1px solid var(--border-strong, var(--border))',
    borderRadius: 7,
    color: 'var(--text)',
    fontSize: 'var(--fs-body)',
    fontWeight: 700,
    cursor: 'pointer',
  },
  buttonDisabled: {
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
    padding: '7px 13px',
    background: 'transparent',
    border: '1px dashed var(--border)',
    borderRadius: 7,
    color: 'var(--text-faint)',
    fontSize: 'var(--fs-body)',
    fontWeight: 600,
    cursor: 'not-allowed',
  },
  smallButton: {
    padding: '4px 9px',
    background: 'transparent',
    border: '1px solid var(--border-strong, var(--border))',
    borderRadius: 6,
    color: 'var(--text)',
    fontSize: 'var(--fs-label)',
    fontWeight: 600,
    cursor: 'pointer',
  },
  panel: {
    marginTop: 10,
    padding: 10,
    border: '1px solid var(--border)',
    borderRadius: 8,
    background: 'transparent',   /* the card behind it is the ground; no second surface */
    overflowX: 'auto',
  },
  warning: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    marginTop: 10,
    padding: '8px 10px',
    border: '1px solid rgb(var(--warn-rgb) / 0.35)',
    background: 'color-mix(in srgb, var(--warn) 10%, var(--surface))',
    borderRadius: 7,
    color: 'var(--warn)',
    fontSize: 'var(--fs-body)',
  },
  ok: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    marginTop: 10,
    padding: '8px 10px',
    border: '1px solid rgb(var(--gain-rgb) / 0.3)',
    background: 'color-mix(in srgb, var(--gain) 10%, var(--surface))',
    borderRadius: 7,
    color: 'var(--gain)',
    fontSize: 'var(--fs-body)',
  },
  refusal: {
    marginTop: 10,
    padding: 10,
    border: '1px solid rgb(var(--loss-rgb) / 0.4)',
    background: 'rgb(var(--loss-rgb) / 0.08)',
    borderRadius: 7,
    color: 'var(--loss)',
  },
  refusalHead: { display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6, fontSize: 'var(--fs-body)' },
  refusalReason: {
    margin: '6px 0 4px',
    fontSize: 'var(--fs-label)',
    lineHeight: 1.5,
    color: 'var(--text)',
    overflowWrap: 'anywhere',
  },
  refusalList: { margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 4 },
  refusalItem: { color: 'var(--text)', fontSize: 'var(--fs-body)', lineHeight: 1.45 },
  pre: {
    margin: '6px 0 0',
    padding: 8,
    background: 'var(--sunken)',
    border: '1px solid var(--border)',
    borderRadius: 6,
    color: 'var(--text-muted, var(--text))',
    fontSize: 'var(--fs-label)',
    overflowX: 'auto',
  },
  table: { width: '100%', borderCollapse: 'collapse', marginTop: 8 },
  th: {
    textAlign: 'left',
    padding: '6px 8px',
    borderBottom: '1px solid var(--border-strong, var(--border))',
    color: 'var(--text-faint)',
    fontSize: 'var(--fs-label)',
    textTransform: 'uppercase',
    letterSpacing: '0.05em',
    whiteSpace: 'nowrap',
  },
  td: { padding: '6px 8px', borderBottom: '1px solid var(--border)', color: 'var(--text)', fontSize: 'var(--fs-body)', verticalAlign: 'top' },
  why: { color: 'var(--text-muted, var(--text))', overflowWrap: 'anywhere' },
};

export default StepUpAuthorization;
