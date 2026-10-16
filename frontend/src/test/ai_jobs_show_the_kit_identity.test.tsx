/**
 * THE JOB CONSOLE NAMES THE CODE THAT WILL RUN — live, against the backend.
 *
 * The page used to print `kit:unstated`. That was not a rendering bug: the
 * platform could accept a job, sign it and hand it to the runner without being
 * able to say which kit would run it, which version of that kit it was, or which
 * file it would read — `dataset_ref` was the literal string
 * `"approved_local_snapshot"`, one value matching no file on disk.
 *
 * These tests assert three things the prose in the page could not:
 *
 *   1. the kit panel is driven by the LIVE control-plane catalogue
 *      (`/api/ai-core/jobs/kits`), and the digest and dataset it prints are the
 *      ones the server sent — not a client-side constant;
 *   2. the dry run shows the pinned identity tuple BEFORE anything is submitted,
 *      and says plainly that dispatch is allowed while running is not;
 *   3. a 409 refusal is rendered BY NAME. `execution_kit_sha256_mismatch` is the
 *      actionable part, and a page that flattened it into "something went wrong"
 *      would have thrown away the one fact the operator needs.
 *
 * Source-truth checks run without a backend, like the console's own file: the
 * retired placeholder must not return, and the page must not grow a hardcoded
 * kit list that could drift from the server's.
 *
 * Recipe (identical to the page sweep):
 *   cd frontend && LIVE_SWEEP=1 npx vitest run src/test/ai_jobs_show_the_kit_identity.test.tsx
 */
import React from 'react';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const LIVE = process.env.LIVE_SWEEP === '1';
const BACKEND = process.env.LIVE_SWEEP_BACKEND ?? 'http://127.0.0.1:8000';
const repoRoot = resolve(__dirname, '../../..');
const JOBS_SOURCE = readFileSync(resolve(repoRoot, 'frontend/src/pages/intelligence/workspaces/JobsWorkspace.tsx'), 'utf8');

function readBootstrapPassword(): string {
  if (process.env.LIVE_SWEEP_PASSWORD) return process.env.LIVE_SWEEP_PASSWORD;
  const env = readFileSync(resolve(repoRoot, '.env'), 'utf8');
  const m = /^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m.exec(env);
  if (!m?.[1]) throw new Error('BOOTSTRAP_SUPERADMIN_PASSWORD not found in .env');
  return m[1].trim().replace(/^["']|["']$/g, '');
}

type KitCatalogue = {
  count: number;
  kits: Array<{ kit: string; job_type: string; contract_sha256: string; dispatch_state: string; run_state: string }>;
  default_dataset_ref: string;
  snapshots: Array<{ dataset_ref: string; file: string; sha256: string; rows: number; is_default: boolean }>;
};

describe('the job console — source truth (no backend needed)', () => {
  /**
   * CODE only. The file's header deliberately NAMES the retired placeholder so
   * the next agent knows what was removed — a grep over the whole file matches
   * that record and not the behaviour, which is exactly how a naive check passes
   * on a broken tree or fails on a correct one.
   */
  const codeOnly = JOBS_SOURCE.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');

  it('no longer prints the placeholder that named no file', () => {
    expect(codeOnly).not.toMatch(/kit:unstated/);
  });

  it('does not carry a hardcoded list of kits or job types', () => {
    // The catalogue is the server's answer. A literal list here would be correct
    // on the day it was written and wrong by the next kit release.
    for (const kit of ['"backtest"', "'backtest'", '"walk_forward"', '"monte_carlo"', '"docs_check"']) {
      expect(codeOnly, `JobsWorkspace must not hardcode ${kit}`).not.toContain(kit);
    }
  });

  it('keeps dispatch and run as two separate statements', () => {
    expect(codeOnly).toMatch(/dispatch_state/);
    expect(codeOnly).toMatch(/run_state/);
    expect(codeOnly).toMatch(/DISPATCH: |RUN: /);
  });

  it('offers no way to execute anything, while saying so in prose', () => {
    // Capability, not vocabulary: the page may SAY "no shell" (it does, and
    // should), but it must not be able to run one.
    for (const verb of ['subprocess', 'child_process', 'exec(', 'executeProposal', '/execute', 'eval(']) {
      expect(codeOnly, `JobsWorkspace must not carry "${verb}"`).not.toContain(verb);
    }
    expect(codeOnly).toMatch(/No shell, no model-written code/);
    expect(codeOnly).toMatch(/cannot\s+\n?\s*bypass|bypass any of them/);
  });
});

describe.skipIf(!LIVE)('the job console names the code that will run — live', () => {
  let token = '';
  let operatorId = '';
  let catalogue: KitCatalogue;
  let interceptorId: number | null = null;

  beforeAll(async () => {
    const { api } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    api.defaults.baseURL = `${BACKEND}/api`;
    // jsdom's XHR adapter enforces CORS and the backend sends no
    // Access-Control-Allow-Origin for the jsdom origin, so every request would
    // die as a status-0 network error. The node http adapter talks to the live
    // backend directly, the way a same-origin browser bundle does.
    api.defaults.adapter = 'http';

    const res = await fetch(`${BACKEND}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'superadmin@hopefx.io', password: readBootstrapPassword() }),
    });
    if (!res.ok) throw new Error(`login failed: ${res.status}`);
    const body = (await res.json()) as { access_token: string; user: Record<string, unknown> };
    token = body.access_token;
    operatorId = String(body.user.id ?? body.user.sub ?? '');
    useStore.getState().setAuth(body.access_token, body.user as never);

    const kitRes = await fetch(`${BACKEND}/api/ai-core/jobs/kits`, { headers: { Authorization: `Bearer ${token}` } });
    if (!kitRes.ok) throw new Error(`live kit catalogue -> ${kitRes.status}`);
    catalogue = (await kitRes.json()) as KitCatalogue;

    interceptorId = api.interceptors.response.use(
      (r) => r,
      (err) => Promise.reject(err),
    );
  }, 60_000);

  afterAll(async () => {
    const { api } = await import('../hooks/useApi');
    if (interceptorId !== null) api.interceptors.response.eject(interceptorId);
  });

  async function renderJobs() {
    const App = (await import('../App')).default;
    cleanup();
    window.history.pushState({}, '', '/intelligence/jobs');
    return render(React.createElement(App));
  }

  const pageText = () => (document.body.textContent ?? '').replace(/\s+/g, ' ');

  it('renders every approved kit from the live control-plane catalogue', async () => {
    await renderJobs();
    await waitFor(() => expect(pageText()).toContain('Approved kits'), { timeout: 30_000 });
    await waitFor(() => expect(pageText()).toMatch(/CONTROL PLANE: \d+ KITS/), { timeout: 30_000 });
    const text = pageText();
    for (const kit of catalogue.kits) {
      expect(text, `${kit.kit} is missing from the kit panel`).toContain(kit.kit);
    }
    // The digest shown must be the one the server pinned.
    const first = catalogue.kits[0];
    if (!first) {
      throw new Error('the live control-plane catalogue listed no approved kits — nothing to pin');
    }
    await waitFor(() => expect(pageText()).toContain(first.contract_sha256.slice(0, 16)), { timeout: 30_000 });
    expect(pageText()).toContain(catalogue.default_dataset_ref);
    // Both states, and the run state is the honest one: no handler release exists.
    expect(pageText()).toMatch(/RUN: RELEASE PENDING/i);
  }, 60_000);

  it('shows the pinned identity before anything is submitted', async () => {
    await renderJobs();
    await waitFor(() => expect(pageText()).toContain('Approved kits'), { timeout: 30_000 });
    const approval = await screen.findByLabelText('Approval reference', {}, { timeout: 25_000 });
    fireEvent.change(approval, { target: { value: 'APPR-2026-LIVE-UI-1' } });
    const dryRun = await screen.findByRole('button', { name: /Verify \(dry run\)/i }, { timeout: 25_000 });
    fireEvent.click(dryRun);

    await waitFor(() => expect(pageText()).toContain('What would be pinned'), { timeout: 30_000 });
    const text = pageText();
    expect(text).toMatch(/DISPATCH: ALLOWED/);
    expect(text).toMatch(/RUN: BLOCKED/);
    expect(text).toContain('execution kit');
    expect(text).toContain(catalogue.default_dataset_ref);
    // The unreleased handler is reported, never glossed.
    expect(text).toMatch(/handler_release_absent/);
    expect(text).toMatch(/no reviewed release/i);
    // Nothing was submitted: no runner call from this test's session.
    expect(text).not.toMatch(/Accepted as /);
  }, 90_000);

  it('a tampered pin is refused BY NAME at the API, and never reaches the runner', async () => {
    const res = await fetch(`${BACKEND}/api/ai-core/jobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        job_type: 'backtest',
        approval_ref: 'APPR-2026-LIVE-UI-1',
        requested_by: operatorId,
        execution_kit: 'backtest',
        execution_kit_sha256: '0'.repeat(64),
      }),
    });
    expect(res.status).toBe(409);
    const detail = (await res.json()) as {
      detail: { refusals: Array<{ reason: string; detail: string }>; message: string };
    };
    expect(detail.detail.refusals[0]?.reason).toBe('execution_kit_sha256_mismatch');
    expect(detail.detail.refusals[0]?.detail).toMatch(/does not match the reviewed contract/);
    expect(detail.detail.message).toMatch(/Nothing was sent to the runner/);
  }, 60_000);

  it('prints the runner\'s own refusal verbatim, and invents no job id', async () => {
    // The form cannot pin a tampered kit — it sends a job type, a profile and an
    // approval reference — so the refusal an operator actually meets is the
    // runner's. It must be the runner's OWN words, and no job id may appear.
    await renderJobs();
    await waitFor(() => expect(pageText()).toContain('Approved kits'), { timeout: 30_000 });
    const approval = await screen.findByLabelText('Approval reference', {}, { timeout: 25_000 });
    fireEvent.change(approval, { target: { value: 'APPR-2026-LIVE-UI-2' } });
    const submit = await screen.findByRole('button', { name: /Submit job/i }, { timeout: 25_000 });
    fireEvent.click(submit);
    await waitFor(() => expect(pageText()).toMatch(/AI job runner is not configured|Refused/), { timeout: 30_000 });
    const text = pageText();
    expect(text).toMatch(/Refused — printed verbatim:/);
    expect(text).toMatch(/AI job runner is not configured/);
    expect(text).not.toMatch(/Accepted as /);
    expect(text).toMatch(/0 tracked/);
  }, 60_000);

  it('names the runner as unreachable without losing the control-plane facts', async () => {
    await renderJobs();
    await waitFor(() => expect(pageText()).toContain('Approved kits'), { timeout: 30_000 });
    await waitFor(() => expect(pageText()).toMatch(/RUNNER CATALOG: (UNAVAILABLE|MEASURED)/), { timeout: 30_000 });
    // The bounded gateway is not configured in this deployment, and the page must
    // say so while still listing the approved kits — the two facts are separate.
    const text = pageText();
    expect(text).toMatch(/Runner says:/);
    for (const kit of catalogue.kits.slice(0, 3)) {
      expect(text).toContain(kit.kit);
    }
  }, 60_000);
});
