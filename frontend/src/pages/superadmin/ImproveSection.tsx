/**
 * pages/superadmin/ImproveSection.tsx — operator control for the self-improvement loop.
 *
 * Reads `/api/admin/improve/status` and drives the three operator actions the
 * server exposes: run one cycle, halt, resume. Every action is audited on the
 * server. This component never edits code and never applies a patch. A cycle
 * files proposals for two-approver review, which is the server's rule, not a
 * choice made here.
 *
 * Halt is written through the server. If Redis is down, the server answers 503
 * and this section shows that answer rather than a halt it did not write.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../../hooks/useApi';
import ImproveRoom3D from './ImproveRoom3D';
import {
  roomHeadline,
  roomSections,
  type ImproveCycleSummary,
  type ImproveStatus,
} from './improveRoom';

function errorText(err: unknown): string {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = e.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  return e.message ?? 'Request failed';
}

export default function ImproveSection() {
  const [status, setStatus] = useState<ImproveStatus | null>(null);
  const [report, setReport] = useState<ImproveCycleSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.get<ImproveStatus>('/admin/improve/status');
      setStatus(res.data);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const runOnce = async () => {
    setBusy(true);
    try {
      const res = await api.post<ImproveCycleSummary>('/admin/improve/run-once');
      setReport(res.data);
      setError(null);
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const setHalt = async (halted: boolean) => {
    setBusy(true);
    try {
      const res = await api.post<ImproveStatus>('/admin/improve/halt', { halted });
      setStatus(res.data);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const sections = useMemo(
    () => (status ? roomSections(status, report) : []),
    [status, report],
  );

  if (!status) {
    return <p role="status">{error ?? 'Loading the self-improvement loop…'}</p>;
  }

  return (
    <div className="space-y-4">
      <ImproveRoom3D sections={sections} headline={roomHeadline(status, report)} />

      <div className="flex flex-wrap gap-grid">
        <button type="button" onClick={runOnce} disabled={busy || status.halted || !status.redis_available}>
          Run one cycle now
        </button>
        {status.halted ? (
          <button type="button" onClick={() => setHalt(false)} disabled={busy}>
            Resume loop
          </button>
        ) : (
          <button type="button" onClick={() => setHalt(true)} disabled={busy || !status.redis_available}>
            Halt loop
          </button>
        )}
      </div>

      {!status.redis_available && (
        <p role="alert">Redis is unavailable. The loop stops when it cannot read the halt switch, and a halt cannot be written.</p>
      )}
      {!status.patcher_configured && (
        <p>No patch generator is configured. Cycles report findings only and propose nothing.</p>
      )}
      {error && <p role="alert">{error}</p>}
      {report && report.checks_skipped.length > 0 && (
        <details>
          <summary>Checks skipped in the last cycle ({report.checks_skipped.length})</summary>
          <ul>
            {report.checks_skipped.map((c) => (
              <li key={c.check}>
                {c.check}: {c.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
