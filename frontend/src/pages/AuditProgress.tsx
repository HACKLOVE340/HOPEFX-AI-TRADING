/**
 * AuditProgress — the audit's own progress, inside the platform.
 *
 * Why this page exists. Everything the audit produced lived in files under
 * `docs/audit/` and `audit-2026-10/`: eighteen review scenes, the saved-view
 * surface, captured frames, injected-defect evidence, and a register of thirty
 * findings. Nothing in the running application linked to any of it, so the
 * platform looked identical whether the last month of work had happened or not.
 *
 * Every number here is read from the backend's own artifacts — the register's
 * index table and the evidence JSON files — served by `/review/summary.json`.
 * This page formats; it does not know anything. Two consequences worth stating:
 * a number on this page cannot drift from the file it came from, and a finding
 * whose status says "awaiting verdict" is shown as awaiting your verdict rather
 * than being quietly rounded up into a completion count.
 *
 * The links leave the SPA on purpose. The review surfaces are self-contained
 * documents with their own fixtures and their own frames; wrapping them in the
 * app shell would put a sidebar around a prototype and change what is being
 * reviewed.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Microscope, ExternalLink, RefreshCw, ShieldCheck, AlertTriangle } from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { Badge, type BadgeVariant } from '../components/Badge';
import { ErrorBanner } from '../components/ErrorBanner';
import { Spinner } from '../components/Spinner';
import { EmptyState } from '../components/EmptyState';

// ── Types (mirroring core/review_surfaces.py `_summary`) ─────────────────────

interface Finding {
  rank: string;
  id: string;
  title: string;
  status: string;
  summary: string;
  kind: 'done' | 'awaiting' | 'open' | 'confirmed' | 'other';
}

interface Run {
  name: string;
  subject: string;
  kind: string;
  measurement: string;
  /** Normalised to a string by `/review/summary.json`; `unknown` tolerates a
   *  server that has not been redeployed yet rather than crashing the page. */
  verdict: unknown;
  injected: number | null;
  href: string;
}

interface Surface {
  name: string;
  group: string;
  summary: string;
  href: string;
}

interface Harness {
  name: string;
  harness: string;
  injected: number | null;
  survived: number | null;
  bad: number | null;
  verdict: string;
  at: string;
  href: string;
}

interface Frame {
  name: string;
  href: string;
}

interface Summary {
  counts: {
    findings: number;
    done: number;
    awaiting: number;
    open: number;
    confirmed: number;
    other: number;
    surfaces: number;
    harnesses: number;
    harnesses_passing: number;
    injected: number;
    runs: number;
    frames: number;
  };
  findings: Finding[];
  awaiting: Finding[];
  surfaces: Surface[];
  harnesses: Harness[];
  runs: Run[];
  frames: Frame[];
  evidence: { name: string; href: string }[];
  documents: { name: string; title: string; href: string }[];
}

/**
 * The register's third column is its **Class** — "confirmed defect / suspected /
 * design decision / suggestion" — an audit classification, not a fix state; rows
 * it has since closed replace that word with the closure. So a row still reading
 * `confirmed` is shown in neutral grey and says exactly that, rather than being
 * coloured as a failure (which would overstate it) or as done (which would
 * understate the register's own word).
 */
/**
 * The artifacts are markdown, so their text arrives with `**FIXED 2026-10-13**`
 * and backticks in it. Printed raw on a card it reads as a typo, so the markers
 * come off — as text, not as HTML: nothing here should be able to introduce
 * markup. The server-rendered page at `/review/` converts bold and code instead,
 * because there the markup is built from escaped text in one place.
 */
const plain = (text: unknown): string => {
  // The summary normalises every artifact's verdict to a string, so this is a
  // second line of defence rather than the first — and it exists because the
  // first line's absence was expensive: `verdict: {url_live: …, url_dead: …}`
  // reached the renderer and React replaced the whole register with its error
  // boundary (minified error #31, "objects are not valid as a React child").
  // A page whose entire job is showing what the audit did must not be able to
  // lose it to a field it did not expect.
  const raw =
    typeof text === 'string'
      ? text
      : text === null || text === undefined
        ? ''
        : typeof text === 'object'
          ? JSON.stringify(text)
          : String(text);
  return raw.replace(/\*\*/g, '').replace(/`/g, '');
};

const KIND_VARIANT: Record<Finding['kind'], BadgeVariant> = {
  done: 'success',
  awaiting: 'warning',
  open: 'danger',
  confirmed: 'neutral',
  other: 'neutral',
};

// ── Page ─────────────────────────────────────────────────────────────────────

export const AuditProgress: React.FC = () => {
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // Relative, and outside the axios `/api` client: this endpoint is served
      // by the review-surfaces module, not by the API, because the audit's own
      // progress should not sit behind the thing it audits.
      const res = await fetch('/review/summary.json', { headers: { Accept: 'application/json' } });
      if (!res.ok) throw new Error(`the review summary returned HTTP ${res.status}`);
      setData((await res.json()) as Summary);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'the review summary could not be read');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const shell = {
    title: 'Audit Progress',
    icon: Microscope,
    width: 'wide' as const,
    subtitle: 'Every finding, review surface and deliberate-defect harness, read from the audit artifacts themselves',
  };

  if (loading && !data) {
    return (
      <PageShell {...shell}>
        <div style={styles.centre}><Spinner /></div>
      </PageShell>
    );
  }

  if (!data) {
    return (
      <PageShell {...shell}>
        <ErrorBanner message={error ?? 'The review summary is unavailable.'} />
        <button onClick={() => void load()} style={styles.button}>
          <RefreshCw size={14} aria-hidden /> Try again
        </button>
      </PageShell>
    );
  }

  const c = data.counts;

  return (
    <PageShell {...shell}>
      {error && <ErrorBanner message={error} />}

      <div style={styles.tiles}>
        <Tile n={c.findings} k="findings in the register" />
        <Tile n={c.done} k="rows the register marks closed" tone="var(--gain)" />
        <Tile n={c.awaiting} k="awaiting your verdict" tone={c.awaiting ? 'var(--warn)' : undefined} />
        <Tile n={c.open} k="rows naming open work" tone={c.open ? 'var(--loss)' : undefined} />
        <Tile n={c.confirmed} k="rows still classed confirmed" />
        <Tile n={c.surfaces} k="review surfaces" />
        <Tile n={c.runs} k="measured runs" />
        <Tile n={c.injected} k="deliberate defects injected" />
        <Tile n={`${c.harnesses_passing}/${c.harnesses}`} k="harnesses proven able to fail" />
        <Tile n={c.frames} k="captured frames" />
      </div>

      {data.awaiting.length > 0 && (
        <section style={styles.section}>
          <h2 style={styles.h2}>
            <AlertTriangle size={14} aria-hidden /> Waiting on you
          </h2>
          <div style={styles.cards}>
            {data.awaiting.map((f) => (
              <div key={f.id} style={styles.card}>
                <div style={styles.cardTitle}>{f.id} — {plain(f.title)}</div>
                <div style={styles.cardMeta}>
                  <Badge variant={KIND_VARIANT[f.kind]}>{plain(f.status)}</Badge>
                </div>
                <p style={styles.cardBody}>{plain(f.summary)}</p>
                <p style={styles.cardFoot}>
                  Tell your agent the verdict — it is recorded against this finding in the register.
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      <section style={styles.section}>
        <h2 style={styles.h2}>Review surfaces</h2>
        <div style={styles.cards}>
          {data.surfaces.map((s) => (
            <div key={s.href} style={styles.card}>
              <div style={styles.cardTitle}>{s.group}</div>
              <p style={styles.cardBody}>{s.summary || 'A self-contained review document.'}</p>
              <a href={s.href} target="_blank" rel="noreferrer" style={styles.link}>
                <ExternalLink size={13} aria-hidden /> open {s.name}
              </a>
            </div>
          ))}
        </div>
      </section>

      {data.frames.length > 0 && (
        <section style={styles.section}>
          <h2 style={styles.h2}>Captured frames</h2>
          <div style={styles.frames}>
            {data.frames.map((f) => (
              <figure key={f.href} style={styles.figure}>
                <a href={f.href} target="_blank" rel="noreferrer">
                  <img src={f.href} alt={f.name} loading="lazy" style={styles.image} />
                </a>
                <figcaption style={styles.caption}>{f.name}</figcaption>
              </figure>
            ))}
          </div>
        </section>
      )}

      <section style={styles.section}>
        <h2 style={styles.h2}>
          <ShieldCheck size={14} aria-hidden /> Controls, and the defects that prove they work
        </h2>
        <p style={styles.note}>
          A control that cannot fail is not a control. Each row is a harness that injects a named
          defect into a disposable copy of the tree and records whether the check caught it.
        </p>
        <div style={styles.tableWrap}>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>suite</th>
                <th style={styles.th}>harness</th>
                <th style={styles.th}>injected</th>
                <th style={styles.th}>survived</th>
                <th style={styles.th}>verdict</th>
                <th style={styles.th}>evidence</th>
              </tr>
            </thead>
            <tbody>
              {data.harnesses.map((h) => (
                <tr key={h.href}>
                  <td style={styles.td}>{h.name}</td>
                  <td style={{ ...styles.td, ...styles.mono }}>{h.harness.split('/').pop()}</td>
                  <td style={styles.td}>{h.injected ?? '—'}</td>
                  <td style={styles.td}>{h.survived ?? '—'}</td>
                  <td style={styles.td}>
                    <Badge variant={h.verdict === 'PASS' ? 'success' : 'danger'}>
                      {h.verdict || 'unknown'}
                    </Badge>
                  </td>
                  <td style={styles.td}>
                    <a href={h.href} target="_blank" rel="noreferrer" style={styles.link}>raw</a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section style={styles.section}>
        <h2 style={styles.h2}>Runs that measured the surfaces</h2>
        <p style={styles.note}>
          A verdict is shown only where the run's own file states one. Where it states none, the
          measurement is shown instead — this page does not decide that a browser run was clean.
        </p>
        <div style={styles.tableWrap}>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>run</th>
                <th style={styles.th}>subject</th>
                <th style={styles.th}>kind</th>
                <th style={styles.th}>what the file states</th>
                <th style={styles.th}>verdict</th>
                <th style={styles.th}>raw</th>
              </tr>
            </thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.href}>
                  <td style={{ ...styles.td, ...styles.mono }}>{r.name}</td>
                  <td style={styles.td}>{plain(r.subject)}</td>
                  <td style={{ ...styles.td, ...styles.mono }}>{r.kind}</td>
                  <td style={{ ...styles.td, ...styles.why }}>{plain(r.measurement)}</td>
                  <td style={styles.td}>
                    {r.verdict
                      ? <Badge variant={r.verdict === 'PASS' ? 'success' : 'danger'}>{plain(r.verdict)}</Badge>
                      : <span style={{ color: 'var(--text-muted)' }}>—</span>}
                  </td>
                  <td style={styles.td}>
                    <a href={r.href} target="_blank" rel="noreferrer" style={styles.link}>raw</a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section style={styles.section}>
        <h2 style={styles.h2}>Findings</h2>
        {data.findings.length === 0 ? (
          <EmptyState
            title="No findings"
            description="The register's index table could not be read from this checkout."
          />
        ) : (
          <div style={styles.tableWrap}>
            <table style={styles.table}>
              <thead>
                <tr>
                  <th style={styles.th}>#</th>
                  <th style={styles.th}>id</th>
                  <th style={styles.th}>finding</th>
                  <th style={styles.th}>the register's class</th>
                  <th style={styles.th}>why it ranks here</th>
                </tr>
              </thead>
              <tbody>
                {data.findings.map((f) => (
                  <tr key={f.id + f.rank}>
                    <td style={{ ...styles.td, ...styles.mono }}>{f.rank}</td>
                    <td style={{ ...styles.td, ...styles.mono }}>{f.id}</td>
                    <td style={styles.td}>{plain(f.title)}</td>
                    <td style={styles.td}>
                      <Badge variant={KIND_VARIANT[f.kind]}>{plain(f.status)}</Badge>
                    </td>
                    <td style={{ ...styles.td, ...styles.why }}>{plain(f.summary)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section style={styles.section}>
        <h2 style={styles.h2}>Documents and evidence files</h2>
        <ul style={styles.list}>
          {data.documents.map((d) => (
            <li key={d.href} style={styles.listItem}>
              <a href={d.href} target="_blank" rel="noreferrer" style={styles.link}>{d.title}</a>
            </li>
          ))}
          {data.evidence.map((e) => (
            <li key={e.href} style={styles.listItem}>
              <a href={e.href} target="_blank" rel="noreferrer" style={styles.link}>{e.name}</a>
            </li>
          ))}
        </ul>
      </section>

      <p style={styles.note}>
        The class is the register&rsquo;s word, verbatim: a row still reading <em>confirmed</em> is a
        confirmed defect the register has not marked closed — not a claim that the code is still
        wrong, and not a claim that it was fixed. The closed rows carry the date and their evidence.
      </p>

      <p style={styles.note}>
        These documents hold no account data and no live figures — the prototype fixtures are
        synthetic and the evidence files hold test counts. That is why this page needs no session of
        its own beyond your admin sign-in, and why the raw files open without one.
      </p>
    </PageShell>
  );
};

// ── Bits ─────────────────────────────────────────────────────────────────────

const Tile: React.FC<{ n: number | string; k: string; tone?: string }> = ({ n, k, tone }) => (
  <div style={styles.tile}>
    <div style={{ ...styles.tileN, color: tone ?? 'var(--text)' }}>{n}</div>
    <div style={styles.tileK}>{k}</div>
  </div>
);

const styles: Record<string, React.CSSProperties> = {
  centre: { display: 'flex', justifyContent: 'center', padding: 48 },
  tiles: {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(168px, 1fr))',
    gap: 12,
    marginBottom: 28,
  },
  tile: {
    background: 'var(--surface)',
    border: '1px solid var(--border)',
    borderRadius: 10,
    padding: '13px 15px',
  },
  tileN: {
    fontSize: 'var(--fs-hero)',   /* the one figure the page is about */
    fontWeight: 650,
    letterSpacing: '-0.02em',
    fontVariantNumeric: 'tabular-nums',
  },
  tileK: {
    color: 'var(--text-muted)',
    fontSize: 'var(--fs-label)',
    textTransform: 'uppercase',
    letterSpacing: '0.06em',
    marginTop: 2,
  },
  section: { marginBottom: 32 },
  h2: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    fontSize: 'var(--fs-label)',
    textTransform: 'uppercase',
    letterSpacing: '0.08em',
    color: 'var(--text-muted)',
    margin: '0 0 12px',
  },
  cards: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 14 },
  card: {
    background: 'var(--surface)',
    border: '1px solid var(--border)',
    borderRadius: 10,
    padding: '15px 17px',
  },
  cardTitle: { fontWeight: 600, marginBottom: 6 },
  cardMeta: { marginBottom: 8 },
  cardBody: { color: 'var(--text-muted)', fontSize: 'var(--fs-body)', margin: '0 0 10px' },
  cardFoot: { color: 'var(--text-muted)', fontSize: 'var(--fs-label)', fontStyle: 'italic', margin: 0 },
  link: { color: 'var(--accent)', textDecoration: 'none', fontSize: 'var(--fs-body)', display: 'inline-flex', alignItems: 'center', gap: 5 },
  frames: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 14 },
  figure: {
    margin: 0,
    background: 'var(--surface)',
    border: '1px solid var(--border)',
    borderRadius: 10,
    overflow: 'hidden',
  },
  image: { display: 'block', width: '100%', height: 'auto', background: 'var(--sunken)' },
  caption: { padding: '8px 12px', fontSize: 'var(--fs-label)', color: 'var(--text-muted)', fontFamily: 'var(--font-mono, monospace)' },
  tableWrap: {
    border: '1px solid var(--border)',
    borderRadius: 10,
    overflow: 'auto',
    background: 'var(--surface)',
  },
  table: { width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' },
  th: {
    textAlign: 'left',
    padding: '9px 12px',
    borderBottom: '1px solid var(--border)',
    color: 'var(--text-muted)',
    fontSize: 'var(--fs-label)',
    textTransform: 'uppercase',
    letterSpacing: '0.05em',
    whiteSpace: 'nowrap',
  },
  td: { padding: '9px 12px', borderBottom: '1px solid var(--border)', verticalAlign: 'top' },
  mono: { fontFamily: 'var(--font-mono, monospace)', fontSize: 'var(--fs-label)', whiteSpace: 'nowrap' },
  why: { color: 'var(--text-muted)', maxWidth: '46ch' },
  list: { listStyle: 'none', margin: 0, padding: 0 },
  listItem: { padding: '7px 0', borderBottom: '1px solid var(--border)' },
  note: { color: 'var(--text-muted)', fontSize: 'var(--fs-body)', marginBottom: 12 },
  button: {
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
    background: 'var(--raised)',
    border: '1px solid var(--border)',
    color: 'var(--text)',
    borderRadius: 8,
    padding: '7px 12px',
    fontSize: 'var(--fs-body)',
    cursor: 'pointer',
  },
};

export default AuditProgress;
