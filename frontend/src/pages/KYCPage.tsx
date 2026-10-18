/**
 * KYC (Know Your Customer) — identity verification flow.
 *
 * Wires to:
 *   GET  /api/kyc/status          — current KYC status
 *   POST /api/kyc/submit          — submit documents
 *   POST /api/kyc/upload          — upload document file (multipart)
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { kycApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { Badge } from '../components/Badge';
import { ErrorBanner } from '../components/ErrorBanner';
import { Spinner } from '../components/Spinner';
import { Check, Circle, CreditCard, FileText, Globe2, Hourglass, IdCard, Lock, Search, Settings, ShieldCheck, Timer, Trash2, Upload, User, X } from 'lucide-react';
/**
 * `unknown` is not a server status — it is the client's answer when it could not
 * ask (F6-01). The catch below used to construct `{ status: 'not_started' }`,
 * so a failed load rendered a specific compliance claim: a user under review was
 * told they had not begun, and the obvious response to that is to upload
 * everything again.
 */
type KYCStatus = 'not_started' | 'pending' | 'under_review' | 'approved' | 'rejected' | 'unknown';

interface KYCState {
  status: KYCStatus;
  submitted_at: string | null;
  reviewed_at: string | null;
  rejection_reason: string | null;
  documents: { type: string; status: string; uploaded_at: string }[];
}

const STATUS_CONFIG: Record<KYCStatus, {
  label: string; color: string; bg: string; border: string; icon: React.ReactNode;
  badgeVariant: 'success' | 'warning' | 'info' | 'danger' | 'neutral';
}> = {
  unknown:      { label: 'Status unavailable', color: 'var(--warn)', bg: '#78350f22', border: '#92400e', icon: '?', badgeVariant: 'warning' },
  not_started:  { label: 'Not Started',  color: 'var(--text-muted)', bg: 'var(--raised)', border: 'var(--border)', icon: <Circle size={16} aria-hidden />, badgeVariant: 'neutral' },
  pending:      { label: 'Pending',       color: 'var(--warn)', bg: 'var(--raised)', border: 'var(--warn)', icon: <Hourglass size={16} aria-hidden />, badgeVariant: 'warning' },
  under_review: { label: 'Under Review',  color: 'var(--focus)', bg: 'var(--accent-edge)', border: 'var(--accent)', icon: <Search size={16} aria-hidden />, badgeVariant: 'info' },
  approved:     { label: 'Approved',      color: 'var(--gain)', bg: 'var(--raised)', border: 'var(--gain)', icon: <Check size={16} aria-hidden />, badgeVariant: 'success' },
  rejected:     { label: 'Rejected',      color: 'var(--loss)', bg: 'var(--raised)', border: 'var(--loss)', icon: <X size={16} aria-hidden />, badgeVariant: 'danger' },
};

const DOC_TYPES = [
  { id: 'passport',         label: 'Passport',          desc: 'Valid government-issued passport' },
  { id: 'national_id',      label: 'National ID',        desc: 'Government-issued national identity card' },
  { id: 'drivers_license',  label: "Driver's License",   desc: "Valid driver's license with photo" },
  { id: 'proof_of_address', label: 'Proof of Address',   desc: 'Utility bill or bank statement (< 3 months)' },
  { id: 'selfie',           label: 'Selfie with ID',     desc: 'Clear photo of you holding your ID' },
];

/**
 * What the page has always told users it needs: a government-issued ID AND
 * proof of address. The submit button only ever checked that *something* had
 * been uploaded, so a single selfie satisfied it — the request went to review
 * and came back rejected, with the requirement stated on screen the whole time.
 */
const IDENTITY_DOC_IDS = ['passport', 'national_id', 'drivers_license'];
const PROOF_OF_ADDRESS_ID = 'proof_of_address';

function missingRequiredDocs(uploaded: string[]): string[] {
  const missing: string[] = [];
  if (!uploaded.some(d => IDENTITY_DOC_IDS.includes(d))) {
    missing.push('a government-issued ID (passport, national ID, or driver\'s licence)');
  }
  if (!uploaded.includes(PROOF_OF_ADDRESS_ID)) {
    missing.push('proof of address');
  }
  return missing;
}

const STEPS = [
  { id: 1, label: 'Upload Documents' },
  { id: 2, label: 'Submit for Review' },
  { id: 3, label: 'Verification Complete' },
];

function getStep(status: KYCStatus): number {
  if (status === 'approved') return 3;
  if (status === 'under_review' || status === 'pending') return 2;
  // 0 = no step highlighted. `unknown` means the status could not be loaded, so
  // placing the user at step 1 would assert they are at the beginning (F6-01).
  if (status === 'unknown') return 0;
  return 1;
}

const StepIndicator: React.FC<{ status: KYCStatus }> = ({ status }) => {
  const current = getStep(status);
  return (
    <div style={{ display: 'flex', alignItems: 'center', marginBottom: 28 }}>
      {STEPS.map((step, idx) => {
        const done   = step.id < current;
        const active = step.id === current;
        return (
          <React.Fragment key={step.id}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, flex: 1 }}>
              <div style={{
                width: 32, height: 32, borderRadius: '50%',
                background: done ? 'color-mix(in srgb, var(--gain) 12%, var(--surface))' : active ? 'var(--accent)' : 'var(--raised)',
                border: `2px solid ${done ? 'var(--gain)' : active ? 'var(--link)' : 'var(--border-strong)'}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: 'var(--fs-body)', fontWeight: 700,
                // F-122: the ACTIVE step is a --accent disc, and --focus
                // (#6b5220) measured 1.32:1 on it. The number inside a solid
                // fill takes the fill's own ink, not the focus ring's colour.
                color: done ? 'var(--gain)' : active ? 'var(--accent-ink)' : 'var(--text-faint)',
              }}>
                {done ? <Check size="1em" aria-label="Completed" /> : step.id}
              </div>
              <span style={{ fontSize: 'var(--fs-label)', color: active ? 'var(--focus)' : done ? 'var(--gain)' : 'var(--text-faint)', fontWeight: active ? 600 : 400, textAlign: 'center' }}>
                {step.label}
              </span>
            </div>
            {idx < STEPS.length - 1 && (
              <div style={{ height: 2, flex: 1, marginBottom: 18, background: done ? 'color-mix(in srgb, var(--gain) 12%, var(--surface))' : 'var(--raised)' }} />
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
};



const KYCPage: React.FC = () => {
  const [kycState, setKycState]     = useState<KYCState | null>(null);
  const [loading, setLoading]       = useState(true);
  const [error, setError]           = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitMsg, setSubmitMsg]   = useState('');
  const [submitOk, setSubmitOk]     = useState(false);
  const [uploads, setUploads]       = useState<Record<string, File>>({});
  const [uploading, setUploading]   = useState<string | null>(null);
  // The picker is the operating system's dialog, so the page cannot show what it
  // contains — but it can say that the picker was opened and that nothing has
  // left the device. Without this, the button produced no visible result at all.
  const [pickerNote, setPickerNote] = useState<string | null>(null);
  const [uploadedDocs, setUploadedDocs] = useState<string[]>([]);
  const [uploadErrors, setUploadErrors] = useState<Record<string, string>>({});
  const fileRefs = useRef<Record<string, HTMLInputElement | null>>({});
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  // The refresh's own answer. A status read that returns the same state used to
  // be invisible, so the control looked inert (the census scored it dead).
  const [readStamp, setReadStamp] = useState<{ n: number; at: string } | null>(null);
  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await kycApi.status();
      if (!mountedRef.current) return;
      const state = res.data as KYCState;
      setKycState(state);
      // Hydrate the "Uploaded" markers from documents the backend already
      // holds, so they persist across refreshes instead of resetting to empty.
      const serverDocs = (state.documents ?? []).map((d) => d.type).filter(Boolean);
      if (serverDocs.length) {
        setUploadedDocs((prev) => Array.from(new Set([...prev, ...serverDocs])));
      }
    } catch {
      if (!mountedRef.current) return;
      setError('Failed to load KYC status. Please refresh.');
      // F6-01: do NOT fabricate 'not_started' here. We did not reach the server,
      // so we know nothing about this user's verification state.
      setKycState({ status: 'unknown', submitted_at: null, reviewed_at: null, rejection_reason: null, documents: [] });
    } finally {
      if (mountedRef.current) {
        setLoading(false);
        setReadStamp((prev) => ({ n: (prev?.n ?? 0) + 1, at: new Date().toLocaleTimeString([], { hour12: false }) }));
      }
    }
  }, []);

  useEffect(() => { loadStatus(); }, [loadStatus]);

  const handleFileSelect = (docType: string, file: File) => {
    if (file.size > 10 * 1024 * 1024) {
      setUploadErrors(prev => ({ ...prev, [docType]: 'File exceeds 10 MB limit.' }));
      return;
    }
    const allowed = ['image/jpeg', 'image/png', 'application/pdf'];
    if (!allowed.includes(file.type)) {
      setUploadErrors(prev => ({ ...prev, [docType]: 'Only JPG, PNG, or PDF files are accepted.' }));
      return;
    }
    setUploadErrors(prev => { const n = { ...prev }; delete n[docType]; return n; });
    setUploads(prev => ({ ...prev, [docType]: file }));
  };

  const handleUpload = async (docType: string) => {
    const file = uploads[docType];
    if (!file) return;
    setUploading(docType);
    setUploadErrors(prev => { const n = { ...prev }; delete n[docType]; return n; });
    try {
      const form = new FormData();
      form.append('document_type', docType);
      form.append('file', file);
      await kycApi.uploadDocument(form);
      setUploadedDocs(prev => [...prev.filter(d => d !== docType), docType]);
      setUploads(prev => { const n = { ...prev }; delete n[docType]; return n; });
    } catch (e: unknown) {
      setUploadErrors(prev => ({ ...prev, [docType]: extractApiError(e, 'Upload failed.') }));
    } finally { setUploading(null); }
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    setSubmitMsg('');
    setSubmitOk(false);
    try {
      // No body: the server derives the document list from what it stored.
      // Sending document_types[] from the browser was a client-supplied claim
      // about which documents exist, on a compliance flow (audit #58).
      await kycApi.submit();
      setSubmitMsg('Documents submitted. Review typically takes 1–2 business days.');
      setSubmitOk(true);
      await loadStatus();
    } catch (e: unknown) {
      setSubmitMsg(extractApiError(e, 'Submission failed. Please try again.'));
      setSubmitOk(false);
    } finally { setSubmitting(false); }
  };

  const status: KYCStatus = kycState?.status ?? 'unknown';
  const cfg    = STATUS_CONFIG[status];
  const canSubmit = status === 'not_started' || status === 'rejected';
  // Enforce what the page already promises, rather than accepting one document
  // and letting the review come back rejected.
  const missing = missingRequiredDocs(uploadedDocs);
  const canSubmitDocs = missing.length === 0;

  const board = useLiveBoard({
    id: 'kyc',
    title: 'Verification board',
    sources: [
      { id: 'status', label: 'Verification status', endpoint: '/api/kyc/status',
        note: 'the document list is inside this answer, not a separate read' },
    ],
  });

  return (
    <PageShell reads={false} width="wide"
        title="Identity Verification (KYC)"
        icon={IdCard}
        subtitle="Complete verification to unlock full trading features and higher withdrawal limits."
        breadcrumbs={[
          { label: 'Home',    href: '/home' },
          { label: 'Profile', href: '/profile' },
          { label: 'KYC Verification' },
        ]}
        badge={
          <Badge variant={cfg.badgeVariant} style={{ fontSize: 'var(--fs-label)'}}>
            {cfg.icon} {cfg.label}
          </Badge>
        }
        actions={
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
            <button
              onClick={loadStatus}
              disabled={loading}
              style={{
                background: 'transparent', border: '1px solid var(--border-strong)',
                borderRadius: 8, color: 'var(--text-dim)', cursor: 'pointer',
                fontSize: 'var(--fs-body)', padding: '6px 14px', display: 'flex', alignItems: 'center', gap: 6,
              }}
            >
              {loading ? <Spinner size="sm" /> : '↻'} Refresh
            </button>
            <span className="text-micro text-faint" data-testid="kyc-read-stamp" aria-live="polite">
              {readStamp ? `read ${readStamp.n} · last at ${readStamp.at}` : 'not read yet'}
            </span>
          </span>
        }
    >

      <div style={{ marginBottom: 20 }}>
        <PayloadWorkspace config={board} testId="kyc-workspace" height={200} />
      </div>

      {pickerNote && (
        <p role="status" data-testid="kyc-picker-note" style={{ margin: '0 0 16px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
          {pickerNote}
        </p>
      )}

      {error && <ErrorBanner message={error} style={{ marginBottom: 20 }} />}

      {loading && !kycState ? (
        <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: 200, gap: 12, color: 'var(--text-muted)' }}>
          <Spinner size="md" /> Loading KYC status…
        </div>
      ) : (
        <>
          <StepIndicator status={status} />

          {/* Status card */}
          <div style={{ background: cfg.bg, border: `1px solid ${cfg.border}`, borderRadius: 12, padding: '20px 24px', marginBottom: 24 }}>
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 16 }}>
              <div style={{
                width: 48, height: 48, borderRadius: 12,
                background: `${cfg.color}22`, border: `1px solid ${cfg.border}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: 'var(--fs-head)', flexShrink: 0,
              }}>
                {cfg.icon}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: cfg.color }}>{cfg.label}</div>
                <div style={{ display: 'flex', gap: 20, marginTop: 6, flexWrap: 'wrap' }}>
                  {kycState?.submitted_at && (
                    <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
                      Submitted: <strong style={{ color: 'var(--text-dim)' }}>{new Date(kycState.submitted_at).toLocaleDateString()}</strong>
                    </span>
                  )}
                  {kycState?.reviewed_at && (
                    <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
                      Reviewed: <strong style={{ color: 'var(--text-dim)' }}>{new Date(kycState.reviewed_at).toLocaleDateString()}</strong>
                    </span>
                  )}
                </div>
                {status === 'approved' && (
                  <p style={{ fontSize: 'var(--fs-body)', color: 'var(--gain)', margin: '8px 0 0' }}>
                    Your identity has been verified. All trading features are unlocked.
                  </p>
                )}
                {status === 'under_review' && (
                  <p style={{ fontSize: 'var(--fs-body)', color: 'var(--link)', margin: '8px 0 0' }}>
                    Your documents are under review. This typically takes 1–2 business days.
                  </p>
                )}
                {status === 'unknown' && (
                  <p style={{ fontSize: 'var(--fs-body)', color: 'var(--warn)', margin: '8px 0 0' }}>
                    We couldn&apos;t reach the verification service, so we don&apos;t know
                    where your application stands. Nothing has changed — refresh to try
                    again, and don&apos;t re-submit documents until this loads.
                  </p>
                )}
                {status === 'pending' && (
                  <p style={{ fontSize: 'var(--fs-body)', color: 'var(--warn)', margin: '8px 0 0' }}>
                    Submission received. Our compliance team will begin review shortly.
                  </p>
                )}
              </div>
            </div>
            {status === 'rejected' && kycState?.rejection_reason && (
              // F-105: the fill was the same token as the heading's ink inside it.
              <div style={{ marginTop: 16, background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: '12px 16px' }}>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)', fontWeight: 700, marginBottom: 4 }}>Rejection Reason</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)', lineHeight: 1.5 }}>{kycState.rejection_reason}</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 8 }}>Please re-upload corrected documents and resubmit.</div>
              </div>
            )}
          </div>

          {/* Previously uploaded docs */}
          {(kycState?.documents ?? []).length > 0 && (
            <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, padding: '18px 22px', marginBottom: 20 }}>
              <h3 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 14px', display: 'flex', alignItems: 'center', gap: 8 }}>
                <span><FileText size="1em" aria-hidden /></span> Submitted Documents
              </h3>
              {kycState!.documents.map((doc, i) => {
                const docLabel = DOC_TYPES.find(d => d.id === doc.type)?.label ?? doc.type;
                const sc = doc.status === 'approved' ? 'var(--gain)' : doc.status === 'rejected' ? 'var(--loss)' : 'var(--warn)';
                return (
                  <div key={doc.type} style={{
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                    padding: '10px 0',
                    borderBottom: i < kycState!.documents.length - 1 ? '1px solid var(--border)' : 'none',
                  }}>
                    <div>
                      <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-strong)', fontWeight: 500 }}>{docLabel}</span>
                      {doc.uploaded_at && (
                        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginLeft: 10 }}>
                          {new Date(doc.uploaded_at).toLocaleDateString()}
                        </span>
                      )}
                    </div>
                    <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: sc, background: `${sc}18`, border: `1px solid ${sc}44`, borderRadius: 6, padding: '2px 8px', textTransform: 'capitalize' }}>
                      {doc.status}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          {/* Upload form */}
          {canSubmit && (
            <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, padding: '22px 24px', marginBottom: 24 }}>
              <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 6px', display: 'flex', alignItems: 'center', gap: 8 }}>
                <span><Upload size="1em" aria-hidden /></span> Upload Documents
              </h3>
              <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '0 0 20px', lineHeight: 1.5 }}>
                Upload at least a government-issued ID and proof of address. Files must be JPG, PNG, or PDF under 10 MB.
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {DOC_TYPES.map(doc => {
                  const isUploaded = uploadedDocs.includes(doc.id);
                  const hasFile    = !!uploads[doc.id];
                  const err        = uploadErrors[doc.id];
                  return (
                    <div key={doc.id} style={{
                      background: isUploaded ? 'color-mix(in srgb, var(--gain) 12%, var(--surface))' : 'var(--raised)',
                      border: `1px solid ${isUploaded ? 'rgb(var(--gain-rgb) / .12)' : err ? 'var(--loss)' : 'var(--raised)'}`,
                      borderRadius: 10, padding: '14px 16px',
                    }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
                        <div>
                          <label id={`kyc-doc-${doc.id}-label`} style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{doc.label}</label>
                          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>{doc.desc}</div>
                        </div>
                        {isUploaded && (
                          <span style={{ fontSize: 'var(--fs-label)', color: 'var(--gain)', fontWeight: 700, background: 'var(--raised)', border: '1px solid var(--gain)', borderRadius: 6, padding: '2px 8px', flexShrink: 0 }}>
                            <Check size="1em" aria-hidden /> Uploaded
                          </span>
                        )}
                      </div>
                      <div style={{ display: 'flex', gap: 8 }}>
                        <input
                          type="file"
                          // Every row's picker is otherwise identical: without the
                          // document's own title there is no way to tell which
                          // one you are about to upload a passport into.
                          aria-labelledby={`kyc-doc-${doc.id}-label`}
                          accept=".jpg,.jpeg,.png,.pdf"
                          ref={el => { fileRefs.current[doc.id] = el; }}
                          onChange={e => { if (e.target.files?.[0]) handleFileSelect(doc.id, e.target.files[0]); }}
                          style={{ display: 'none' }}
                        />
                        <button
                          // Five pickers all announced "Choose file…" and nothing
                          // else: which document each one uploads was visible on
                          // screen and absent from the accessible name.
                          aria-label={`Choose file for ${doc.label}`}
                          onClick={() => {
                            setPickerNote(
                              `File picker opened for ${doc.label ?? doc.id} — nothing is uploaded until you choose a file and press Upload.`,
                            );
                            fileRefs.current[doc.id]?.click();
                          }}
                          style={{
                            background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8,
                            color: hasFile ? 'var(--text-strong)' : 'var(--text-muted)', cursor: 'pointer',
                            fontSize: 'var(--fs-body)', padding: '8px 14px', flex: 1, textAlign: 'left',
                            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                          }}
                        >
                          {uploads[doc.id]?.name ?? 'Choose file…'}
                        </button>
                        <button
                          onClick={() => handleUpload(doc.id)}
                          disabled={!hasFile || uploading === doc.id}
                          style={{
                            background: hasFile ? 'var(--accent)' : 'var(--raised)',
                            border: `1px solid ${hasFile ? 'var(--link)' : 'var(--border-strong)'}`,
                            borderRadius: 8, color: hasFile ? 'var(--focus)' : 'var(--text-faint)',
                            cursor: hasFile ? 'pointer' : 'not-allowed',
                            fontSize: 'var(--fs-body)', fontWeight: 600, padding: '8px 16px',
                            display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0,
                          }}
                        >
                          {uploading === doc.id ? <Spinner size="sm" /> : '↑'} Upload
                        </button>
                      </div>
                      {err && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', marginTop: 6 }}>{err}</div>}
                    </div>
                  );
                })}
              </div>

              {submitMsg && (
                <div style={{
                  background: submitOk ? 'var(--gain)' : 'var(--loss)',
                  border: `1px solid ${submitOk ? 'rgb(var(--gain-rgb) / .12)' : 'var(--loss)'}`,
                  borderRadius: 8, color: submitOk ? 'var(--on-gain)' : 'var(--on-danger)',
                  fontSize: 'var(--fs-body)', padding: '12px 16px', margin: '18px 0 0', lineHeight: 1.5,
                }}>
                  {submitMsg}
                </div>
              )}

              {missing.length > 0 && uploadedDocs.length > 0 && (
                <div style={{
                  background: 'color-mix(in srgb, var(--warn) 12%, var(--surface))', border: '1px solid var(--warn)', borderRadius: 8,
                  color: 'var(--warn)', fontSize: 'var(--fs-body)', padding: '12px 16px', margin: '18px 0 0', lineHeight: 1.5,
                }}>
                  Still needed before you can submit: {missing.join(' and ')}.
                </div>
              )}

              <button
                onClick={handleSubmit}
                disabled={submitting || !canSubmitDocs}
                style={{
                  background: canSubmitDocs ? 'var(--accent)' : 'var(--raised)',
                  border: `1px solid ${canSubmitDocs ? 'var(--link)' : 'var(--border-strong)'}`,
                  borderRadius: 10, color: canSubmitDocs ? '#fff' : 'var(--text-faint)',
                  cursor: canSubmitDocs ? 'pointer' : 'not-allowed',
                  fontSize: 'var(--fs-body)', fontWeight: 700, padding: '13px 28px',
                  marginTop: 18, width: '100%',
                  display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
                }}
              >
                {submitting ? <><Spinner size="sm" /> Submitting…</> : `Submit for Review (${uploadedDocs.length} document${uploadedDocs.length !== 1 ? 's' : ''})`}
              </button>
            </div>
          )}

          {/* Info grid */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12, marginBottom: 28 }}>
            {[
              { icon: <Lock size={16} aria-hidden />, title: 'AES-256 Encrypted',  body: 'All documents are encrypted at rest and in transit.' },
              { icon: <Timer size={16} aria-hidden />, title: '1–2 Business Days',  body: 'Most verifications are completed within 48 hours.' },
              { icon: <Globe2 size={16} aria-hidden />, title: '180+ Countries',      body: 'We accept IDs from 180+ countries and territories.' },
              { icon: <Trash2 size={16} aria-hidden />, title: 'GDPR Compliant',     body: 'Documents are retained only as required by regulation.' },
            ].map(({ icon, title, body }) => (
              <div key={title} style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10, padding: '14px 16px' }}>
                <div style={{ fontSize: 'var(--fs-head)', marginBottom: 8 }}>{icon}</div>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 4 }}>{title}</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', lineHeight: 1.5 }}>{body}</div>
              </div>
            ))}
          </div>

          <CrossLinkBar title="Related" style={{ marginTop: 20 }} links={[
            { label: 'Profile',   href: '/profile',            icon: User, color: 'var(--focus)' },
            { label: 'Security',  href: '/settings?tab=security', icon: ShieldCheck, color: 'var(--loss)' },
            { label: 'Wallet',    href: '/wallet',             icon: CreditCard, color: 'var(--gain)' },
            { label: 'Settings',  href: '/settings',           icon: Settings, color: 'var(--text-muted)' },
          ]} />
        </>
      )}
    </PageShell>
  );
};

export default KYCPage;
