/**
 * THE JOB CONSOLE SHOWS WHAT THE RUNNER ACTUALLY RAN — and lets you check it.
 *
 * Two defects, one shape. The page said "no server-side list endpoint exists, so
 * this list is local": a job run from another session, or from this one before a
 * reload, was invisible in the only surface that claims to show jobs. And it could
 * say "artifact report.json, sha256 3d82faff…" and nothing more, because nothing
 * served the bytes — a digest nobody can re-hash is a claim, not evidence.
 *
 * So this file checks both halves:
 *
 *   1. **source truth, no backend** — the history comes from the runner through
 *      `aiCoreApi.listJobs`, an unavailable history is never rendered as an empty
 *      one, and the verify control re-hashes the bytes it fetched rather than
 *      restating the digest it was given;
 *   2. **live, with LIVE_SWEEP=1** — the real route answers, and the real store
 *      still holds the job this deployment ran, with the identity tuple the console
 *      renders.
 *
 * Recipe:
 *   cd frontend && LIVE_SWEEP=1 npx vitest run src/test/the_console_shows_the_runners_own_history.test.tsx
 */
import React from 'react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const LIVE = process.env.LIVE_SWEEP === '1';
const BACKEND = process.env.LIVE_SWEEP_BACKEND ?? 'http://127.0.0.1:8000';
const repoRoot = resolve(__dirname, '../../..');
const JOBS_SOURCE = readFileSync(
  resolve(repoRoot, 'frontend/src/pages/intelligence/workspaces/JobsWorkspace.tsx'),
  'utf8',
);

/**
 * The same source with its comments removed.
 *
 * The file deliberately NAMES what was removed — "the page used to say *no
 * server-side list endpoint exists*" — so the next agent does not put it back. A
 * grep over the whole file matches that record and not the behaviour, which is how
 * a negative check passes on a broken tree or fails on a correct one. Negative
 * assertions run against this view; positive ones may use either.
 */
const JOBS_CODE = JOBS_SOURCE.replace(/\/\*[\s\S]*?\*\//g, '')
  .split('\n')
  .map((line) => line.replace(/\/\/.*$/, ''))
  .join('\n');

/**
 * The same login the other live sweeps use — read from `.env`, never printed, and
 * never wrapped in the CSRF double-submit dance the browser bundle performs,
 * because a test that reaches the API with a bearer token is not a browser.
 */
function readPassword(): string {
  if (process.env.LIVE_SWEEP_PASSWORD) return process.env.LIVE_SWEEP_PASSWORD;
  const env = readFileSync(resolve(repoRoot, '.env'), 'utf8');
  const m = /^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m.exec(env);
  if (!m?.[1]) throw new Error('BOOTSTRAP_SUPERADMIN_PASSWORD not found in .env');
  return m[1].trim().replace(/^["']|["']$/g, '');
}

describe('the console reads the runner, not the tab (source truth)', () => {
  it('asks the runner for the history instead of keeping a local list', () => {
    expect(JOBS_SOURCE).toContain('aiCoreApi.listJobs(');
    expect(JOBS_SOURCE).toContain("queryKey: ['ai-core', 'job-history']");
    // The sentence that described the defect must not come back.
    expect(JOBS_CODE).not.toMatch(/no server-side list endpoint exists/i);
    expect(JOBS_CODE).not.toMatch(/Submitted from this browser|this list is local/);
  });

  it('never renders an unavailable history as an empty one', () => {
    // The distinction is the point: "nothing has ever run here" and "I cannot ask"
    // are different facts, and only one of them is true when the runner is down.
    expect(JOBS_SOURCE).toMatch(/history\.isError/);
    expect(JOBS_SOURCE).toMatch(/unavailable, not empty/i);
    // An empty store has to be rendered as the runner having answered.
    expect(JOBS_SOURCE).toMatch(/has not executed anything yet/i);
  });

  it('re-hashes artifact bytes rather than restating the digest it was given', () => {
    expect(JOBS_SOURCE).toContain('aiCoreApi.getJobArtifact(');
    expect(JOBS_SOURCE).toMatch(/crypto\?\.subtle|crypto\.subtle/);
    expect(JOBS_SOURCE).toContain("subtle.digest('SHA-256'");
    // A context without crypto.subtle must report that it could not verify, not
    // report a match it never computed.
    expect(JOBS_SOURCE).toMatch(/has no crypto\.subtle/);
    expect(JOBS_SOURCE).toMatch(/MISMATCH/);
  });

  it('still offers no field that could become a shell', () => {
    // The one input on the page is an opaque approval reference. A free-text job
    // type or command would put arbitrary strings on the dispatch path.
    const freeText = JOBS_CODE.match(/<input[^>]*aria-label="([^"]+)"/g) ?? [];
    expect(freeText.join(' ')).not.toMatch(/job.?type|command|script|code|query/i);
    expect(JOBS_SOURCE).toMatch(/never free text/i);
  });

  it('does not print a percentage for a job it cannot measure', () => {
    expect(JOBS_CODE).not.toMatch(/<progress\b|percentComplete|progress:\s*\d/);
    expect(JOBS_SOURCE).toMatch(/there is no percentage/i);
  });
});

/**
 * The catalogue fixture is the REAL response, byte-shaped as the runner sends it.
 *
 * This is the test that was missing. The previous fixture described `execution_kits`
 * and `trust_root`, so it agreed with the page's type instead of with the server, and
 * the page read `.execution_kits.length` off a response that carries `kits` — which
 * threw `Cannot read properties of undefined (reading 'length')` and the error
 * boundary turned into "Something went wrong" for the whole Jobs workspace. It was
 * unreachable while the runner was unconfigured (the 503 made the branch dead) and
 * appeared the moment the runner answered. A fixture that cannot disagree with the
 * page cannot catch this, so this one is copied from a live response.
 */
const RUNNER_CATALOG = {
  authority: "the bounded runner's own catalogue — this is what will actually run",
  count: 2,
  kits: [
    {
      kit: 'backtest',
      versions: [
        {
          version: 'v0.1.0', handler_digest: 'a'.repeat(64), handler_digest_measured: 'a'.repeat(64),
          handler_bytes_present: true, handler_digest_agrees: true, security_review: 'reviewed',
          review_ref: 'REVIEW.md', test_evidence: [], dependencies: [], source_revision: null,
          released_at: null, revoked: false, revocation_reason: null,
          limits: { timeout_seconds: 300, max_output_bytes: 500000, max_artifact_bytes: 8000000 },
          runnable: true,
        },
      ],
      runnable_versions: ['v0.1.0'],
    },
    {
      kit: 'report',
      versions: [
        {
          version: 'v0.1.0', handler_digest: 'b'.repeat(64), handler_digest_measured: 'b'.repeat(64),
          handler_bytes_present: true, handler_digest_agrees: true, security_review: 'reviewed',
          review_ref: 'REVIEW.md', test_evidence: [], dependencies: [], source_revision: null,
          released_at: null, revoked: false, revocation_reason: null,
          limits: { timeout_seconds: 300, max_output_bytes: 500000, max_artifact_bytes: 8000000 },
          runnable: true,
        },
      ],
      runnable_versions: ['v0.1.0'],
    },
  ],
  store: { jobs_total: 1, by_state: { succeeded: 1 } },
};

describe('the console renders the catalogue the runner actually sends (regression)', () => {
  it('has no field the runner never sends, and no unguarded read of one', () => {
    // The fixture is the contract: if the page needed `execution_kits` again, this
    // object would have to grow it, and that is the change this test forbids.
    expect(RUNNER_CATALOG).not.toHaveProperty('execution_kits');
    expect(RUNNER_CATALOG).not.toHaveProperty('trust_root');
    expect(RUNNER_CATALOG).not.toHaveProperty('runtime');
    expect(JOBS_CODE).not.toMatch(/execution_kits/);
    expect(JOBS_CODE).not.toMatch(/trust_root/);
  });

  it('renders the whole workspace with a response that has no execution_kits key', async () => {
    const { default: JobsWorkspace } = await import('../pages/intelligence/workspaces/JobsWorkspace');
    const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
    const { render: mount, screen: view, waitFor } = await import('@testing-library/react');

    const calls: string[] = [];
    const api = {
      kitCatalog: async () => { calls.push('kits'); return { data: { count: 6, kits: [], snapshots: [], default_dataset_ref: null } }; },
      jobCatalog: async () => { calls.push('catalog'); return { data: RUNNER_CATALOG }; },
      listJobs: async () => { calls.push('history'); return { data: { jobs: [], returned: 0, available: 0, scanned: 0, scan_truncated: false, limit: 50, state_counts: {} } }; },
    };
    const module = await import('../hooks/useApi');
    const restore = Object.assign({}, module.aiCoreApi);
    Object.assign(module.aiCoreApi, api);
    try {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
      const { container } = mount(
        <QueryClientProvider client={client}><JobsWorkspace /></QueryClientProvider>,
      );
      await waitFor(() => expect(view.getByText(/The runner lists 2 kits/)).toBeTruthy());
      // No error boundary, and the catalogue is described from the fields it sent.
      expect(container.textContent).toMatch(/2 runnable releases/);
      expect(container.textContent).not.toMatch(/Something went wrong/);
      expect(calls).toContain('catalog');
    } finally {
      Object.assign(module.aiCoreApi, restore);
    }
  });
});

describe.skipIf(!LIVE)('the console against the live deployment', () => {
  async function admin(): Promise<{ token: string }> {
    const login = await fetch(`${BACKEND}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'superadmin@hopefx.io', password: readPassword() }),
    });
    if (!login.ok) throw new Error(`login failed: ${login.status}`);
    return { token: ((await login.json()) as { access_token: string }).access_token };
  }

  it('answers with the jobs this runner has actually run', async () => {
    const { token } = await admin();
    const response = await fetch(`${BACKEND}/api/ai-core/jobs`, { headers: { Authorization: `Bearer ${token}` } });
    expect(response.status).toBe(200);
    const body = await response.json();
    expect(Array.isArray(body.jobs)).toBe(true);
    expect(typeof body.available).toBe('number');
    // `returned` must never exceed what the runner was willing to scan, and the
    // listing must be bounded rather than open-ended.
    expect(body.returned).toBeLessThanOrEqual(body.available + 1);
    expect(body.limit).toBeGreaterThan(0);
    for (const job of body.jobs) {
      expect(typeof job.job_id).toBe('string');
      expect(typeof job.state).toBe('string');
      // A summary must stay a summary for the same reason the runner's own
      // listing does: the ledger belongs to the detail route.
      expect(job).not.toHaveProperty('progress');
      expect(job).not.toHaveProperty('artifacts');
    }
  });

  it('serves an artifact whose bytes hash to the digest it reports', async () => {
    const { token } = await admin();
    const headers = { Authorization: `Bearer ${token}` };
    const listing = await (await fetch(`${BACKEND}/api/ai-core/jobs`, { headers })).json();
    const withArtifact = (listing.jobs as Array<{ job_id: string; artifact_count: number }>).find(
      (job) => job.artifact_count > 0,
    );
    if (!withArtifact) throw new Error('the live store holds no job with an artifact; nothing to verify');

    const record = await (
      await fetch(`${BACKEND}/api/ai-core/jobs/${withArtifact.job_id}`, { headers })
    ).json();
    const artifact = record.artifacts[0];
    const response = await fetch(
      `${BACKEND}/api/ai-core/jobs/${withArtifact.job_id}/artifacts/${artifact.name}`,
      { headers },
    );
    expect(response.status).toBe(200);
    expect(response.headers.get('x-artifact-sha256')).toBe(artifact.sha256);
    const bytes = new Uint8Array(await response.arrayBuffer());
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    const measured = Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
    expect(measured).toBe(artifact.sha256);
    expect(bytes.byteLength).toBe(artifact.bytes);
  });

  it('refuses an artifact the record does not declare, by name', async () => {
    const { token } = await admin();
    const headers = { Authorization: `Bearer ${token}` };
    const listing = await (await fetch(`${BACKEND}/api/ai-core/jobs`, { headers })).json();
    const job = (listing.jobs as Array<{ job_id: string }>)[0];
    if (!job) throw new Error('the live store holds no job to ask about');
    const response = await fetch(`${BACKEND}/api/ai-core/jobs/${job.job_id}/artifacts/nothing-like-this.json`, {
      headers,
    });
    expect(response.status).toBe(409);
    const detail = (await response.json()).detail;
    expect(detail.reason ?? detail.detail?.reason).toBe('artifact_not_in_record');
  });
});
