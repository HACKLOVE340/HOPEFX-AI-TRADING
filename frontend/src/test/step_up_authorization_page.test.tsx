/**
 * The step-up surface must be the mechanism, not a picture of it.
 *
 * F-84 is the finding that the biometric authorization had six backend routes and
 * no caller: the proof could not be minted from the platform, so the mechanism
 * authorized nothing. The failures worth testing are therefore the ones that
 * would put that page back — a page that renders but mints nothing:
 *
 *   * an unreachable policy is reported as an outage, never as "no matcher is
 *     configured" or "not enrolled" — those are answers, and nobody gave one;
 *   * the emulated matcher is labelled emulated everywhere it appears, and the
 *     browser-side emulated frame source is offered **only** when the deployment
 *     itself enabled it (the page cannot turn the emulated path on);
 *   * a challenge is asked for with the intervention id, and the refusal the
 *     backend raises for a mismatched action is shown rather than swallowed;
 *   * a refused verification renders the failed checks **by name**, one per check,
 *     which is what makes a failed biometric auditable;
 *   * a proof that is in hand is what enables execution, and the operation is
 *     executed with `step_up_proof` — the proof the operator actually minted;
 *   * an unread ledger says so instead of showing zero attempts.
 *
 * Every fetch is mocked at the axios boundary (`../hooks/useApi`), so what is
 * asserted is the page's own behaviour: which route it calls, with what body, and
 * what it renders for each answer the backend can give.
 */
import React from 'react';
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest';
import { render, screen, cleanup, within, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import StepUpAuthorization from '../pages/StepUpAuthorization';

// ── The axios boundary ───────────────────────────────────────────────────────

const get = vi.fn();
const post = vi.fn();

vi.mock('../hooks/useApi', () => ({
  api: {
    get: (...args: unknown[]) => get(...args),
    post: (...args: unknown[]) => post(...args),
  },
}));

// ── Fixtures shaped exactly like the routes ──────────────────────────────────

const policy = (over: Partial<Record<string, unknown>> = {}) => ({
  mode: 'either',
  modes: {
    off: 'proofs are not accepted; an operator intervention needs the dual-control approval',
    either: 'an approval or a bound step-up proof authorizes the action',
    enforce: 'a bound step-up proof is required; an approval alone is refused',
  },
  factors_required: ['face', 'second_factor'],
  matcher: { name: 'emulated-face', version: '1.0.0', kind: 'emulated' },
  emulated_path_enabled: false,
  enrolled: true,
  enrolled_kind: 'emulated',
  enrolled_at: '2026-10-13T20:00:00+00:00',
  liveness: { min_frames: 3 },
  operator: 'superadmin@hopefx.io',
  would_refuse_with: null,
  ...over,
});

const challenge = (over: Partial<Record<string, unknown>> = {}) => ({
  challenge_id: 'chg_abc123',
  nonce: 'nonce-7f3a',
  action: 'trading.close_position',
  scope: 'acct_1',
  parameters_hash: 'phash_0123456789abcdef0123456789abcdef',
  binding_hash: 'bhash_0123456789abcdef0123456789abcdef',
  factors_required: ['face', 'second_factor'],
  matcher: { name: 'emulated-face', version: '1.0.0', kind: 'emulated' },
  liveness: { min_frames: 3 },
  issued_at: '2026-10-13T20:01:00+00:00',
  expires_at: '2026-10-13T20:06:00+00:00',
  ttl_seconds: 300,
  ...over,
});

const proof = {
  proof_id: 'proof_9f8e7d',
  action: 'trading.close_position',
  scope: 'acct_1',
  parameters_hash: 'phash_0123456789abcdef0123456789abcdef',
  binding_hash: 'bhash_0123456789abcdef0123456789abcdef',
  factors: ['face', 'second_factor'],
  matcher: 'emulated-face@1.0.0',
  matcher_kind: 'emulated',
  issued_at: '2026-10-13T20:02:00+00:00',
  expires_at: '2026-10-13T20:12:00+00:00',
};

const ledger = (over: Partial<Record<string, unknown>> = {}) => ({
  challenge_id: 'chg_abc123',
  action: 'trading.close_position',
  scope: 'acct_1',
  factors_required: ['face', 'second_factor'],
  issued_at: '2026-10-13T20:01:00+00:00',
  expires_at: '2026-10-13T20:06:00+00:00',
  challenge_consumed_at: null,
  attempts: [
    {
      attempt_id: 'sa_1', factor: 'face', outcome: 'failed',
      reason: 'frames_are_identical: every frame presented is the same frame repeated',
      score: 0.12, at: '2026-10-13T20:02:30+00:00',
    },
    {
      attempt_id: 'sa_2', factor: 'second_factor', outcome: 'not_attempted',
      reason: 'the face factor did not pass, so the second factor was not run',
      score: null, at: '2026-10-13T20:02:30+00:00',
    },
  ],
  // The route answers `null` while no proof has been minted. The fixture used to
  // carry an object here, and the page crashed on `'proof_id' in null` the first
  // time it met the real shape — live, on the running platform.
  proof: null,
  attempts_recorded: 2,
  ...over,
});

const queue = {
  pending: [
    {
      intervention_id: 'itv_1', state: 'approved', actor: 'admin@hopefx.io',
      recorded_at: '2026-10-13T19:59:00+00:00',
      detail: { account_user_id: 'acct_1', position_id: 'pos_9', reason: 'risk breach' },
    },
    {
      intervention_id: 'itv_2', state: 'requested', actor: 'admin@hopefx.io',
      recorded_at: '2026-10-13T20:00:00+00:00',
      detail: { account_user_id: 'acct_2', position_id: 'pos_3', reason: 'exposure' },
    },
  ],
  pending_count: 2,
  mode: 'paper',
  action: 'trading.close_position',
  note: 'A request is made by one operator and approved by a different one; the approval is bound to that exact account and position and is spent once.',
};

/**
 * An axios-shaped failure. Marked, because a plain object would otherwise be read
 * as a successful response with that body — which is exactly the bug this marker
 * prevents: a refusal object resolved as `{data: refusal}` rendered a challenge
 * with no fields instead of the refusal the backend sent.
 */
const httpError = (status: number, data: unknown) => ({ __httpError: true as const, response: { status, data } });

/** A refusal exactly as `_refusal()` builds it: 403 with failed_checks. */
const refusal = (failedChecks: string[], detail: Record<string, unknown> = {}) =>
  httpError(403, { detail: { failed_checks: failedChecks, detail } });

const isFailure = (answer: unknown): boolean =>
  answer instanceof Error || Boolean(answer && typeof answer === 'object' && '__httpError' in answer);

/** Route the two verbs by URL, so an unexpected call is a test failure. */
function route(routes: { gets?: Record<string, unknown>; posts?: Record<string, unknown>; policy?: unknown }) {
  get.mockImplementation((url: string) => {
    if (url.includes('/step-up/attempts/')) {
      const answer = routes.gets?.['attempts'];
      return isFailure(answer) ? Promise.reject(answer) : Promise.resolve({ data: answer ?? ledger() });
    }
    if (url.includes('/trading/interventions')) {
      const answer = routes.gets?.['interventions'];
      return isFailure(answer) ? Promise.reject(answer) : Promise.resolve({ data: answer ?? queue });
    }
    if (url.includes('/step-up/status')) {
      const answer = routes.policy ?? policy();
      return isFailure(answer) ? Promise.reject(answer) : Promise.resolve({ data: answer });
    }
    return Promise.reject(new Error(`unexpected GET ${url}`));
  });
  post.mockImplementation((url: string) => {
    const key = Object.keys(routes.posts ?? {}).find((k) => url.includes(k));
    if (!key) return Promise.reject(new Error(`unexpected POST ${url}`));
    const answer = routes.posts![key];
    return isFailure(answer) ? Promise.reject(answer) : Promise.resolve({ data: answer });
  });
}

const renderPage = () =>
  render(
    <MemoryRouter>
      <StepUpAuthorization />
    </MemoryRouter>,
  );

/**
 * A challenge has to be bound to an operation before the page will ask for one:
 * an intervention id, or the operation's own parameters. The route refuses
 * `{action, scope}` alone with a 400 — measured live, against the running
 * platform, which is why the page now carries this gate — so every test that
 * reaches the challenge goes through here rather than clicking a button the
 * backend would reject.
 */
const bindTheOperation = (mode: 'intervention' | 'parameters' = 'intervention') => {
  if (mode === 'intervention') {
    fireEvent.change(screen.getByLabelText('intervention id'), { target: { value: 'itv_1' } });
  } else {
    fireEvent.change(screen.getByLabelText('operation parameters (JSON object)'), {
      target: { value: '{"account_id":"acct_1","position_id":"pos_9"}' },
    });
    // The scope is part of the binding digest, so the free-form path needs it too.
    fireEvent.change(screen.getByLabelText('scope (account), optional'), { target: { value: 'acct_1' } });
  }
};

beforeEach(() => {
  get.mockReset();
  post.mockReset();
  route({});
});

afterEach(cleanup);

// ── The policy, before the attempt ───────────────────────────────────────────

describe('the deployment policy is shown before the attempt', () => {
  it('renders the mode, the matcher and the enrolment state', async () => {
    renderPage();
    expect(await screen.findByText('an approval or a bound step-up proof authorizes the action')).toBeTruthy();
    expect(screen.getByText('emulated-face@1.0.0')).toBeTruthy();
    expect(screen.getByText('emulated', { selector: 'span' })).toBeTruthy();
    expect(screen.getByText(/emulated matcher — a proof minted here is emulated evidence/)).toBeTruthy();
    expect(screen.getByText(/A proof can be minted for this account/)).toBeTruthy();
  });

  it('shows the refusal a proof would meet, in the backend’s own words', async () => {
    route({
      policy: policy({
        enrolled: false,
        would_refuse_with: 'no_enrolled_reference — enrol a reference for this account before a proof can be minted',
      }),
    });
    renderPage();
    expect(await screen.findByText(/no_enrolled_reference — enrol a reference/)).toBeTruthy();
  });

  it('an unreachable policy is an outage, not an empty policy', async () => {
    route({ policy: new Error('network down') });
    renderPage();
    // When the policy cannot be read the page must not render the flow at all:
    // every fact in it would be invented.
    expect(await screen.findByText(/the step-up policy could not be read — network down/)).toBeTruthy();
    expect(screen.queryByText('an approval or a bound step-up proof authorizes the action')).toBeNull();
  });
});

// ── The emulated path is the deployment's decision, never the page's ─────────

describe('the emulated path', () => {
  it('is reported as enabled only when the deployment enabled it', async () => {
    route({ policy: policy({ emulated_path_enabled: true }) });
    renderPage();
    expect(await screen.findByText('enabled by the deployment')).toBeTruthy();
  });

  it('does not offer a browser-side emulated frame source when the deployment disabled it', async () => {
    route({ policy: policy({ emulated_path_enabled: false }) });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    // The sentence that would offer the fallback must be absent, and the reason
    // is the flag: a page that can substitute frames on a deployment that did not
    // enable the emulated path is a page that can forge presence.
    expect(screen.queryByText(/falls back to a labelled emulated frame source/)).toBeNull();
  });
});

  it('refuses to capture frames when the emulated path is disabled and the host has no camera', async () => {
    // The gate that matters: with the emulated path disabled, a host with no
    // camera cannot produce frames, and the page must say so rather than
    // substituting frames the deployment did not authorize.
    route({ policy: policy({ emulated_path_enabled: false }), posts: { 'step-up/challenge': challenge() } });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    await screen.findAllByText('chg_abc123');
    screen.getByText(/Capture 3 frames/).closest('button')!.click();
    expect(await screen.findByText(/no frames could be captured/)).toBeTruthy();
    expect(screen.getByText(/exposes no camera/)).toBeTruthy();
    expect(screen.queryByText(/3 frame\(s\) captured/)).toBeNull();
  });

// ── The challenge ────────────────────────────────────────────────────────────

describe('the challenge is asked for and shown', () => {
  it('sends the intervention id and renders the nonce and the binding', async () => {
    route({ posts: { 'step-up/challenge': challenge() } });
    renderPage();
    await screen.findByText(/A proof can be minted/);

    const input = screen.getByPlaceholderText(/leave empty to bind only the action/) as HTMLInputElement;
    // By event, not by assignment: React's value tracker ignores a raw `.value =`,
    // so the state never changed and the challenge went out unbound. The assertion
    // that caught it is the body check below.
    fireEvent.change(input, { target: { value: 'itv_1' } });

    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();

    await waitFor(() => expect(post).toHaveBeenCalled());
    const [url, body] = post.mock.calls[0] as [string, { intervention_id?: string }];
    expect(url).toBe('/superadmin/step-up/challenge');
    expect(body.intervention_id).toBe('itv_1');

    expect(await screen.findByText('nonce-7f3a')).toBeTruthy();
    expect((await screen.findAllByText('chg_abc123')).length).toBeGreaterThan(0);
    expect(screen.getByText(/phash_0123456789abcdef/)).toBeTruthy();
  });

  it('shows the backend’s refusal when no challenge is issued', async () => {
    route({ posts: { 'step-up/challenge': refusal(['step_up_disabled: HOPEFX_STEP_UP=off on this deployment']) } });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    expect(await screen.findByText(/step_up_disabled/)).toBeTruthy();
  });
});

// ── The binding a challenge cannot be issued without ─────────────────────────

describe('the challenge binding is required', () => {
  it('will not ask for a challenge until the operation is bound', async () => {
    renderPage();
    await screen.findByText(/A proof can be minted/);

    const ask = () => screen.getByText('Request a challenge').closest('button') as HTMLButtonElement;
    // Nothing typed: the page says why it is not asking, rather than sending a
    // body the route refuses with a 400 and rendering that as the answer.
    expect(ask().disabled).toBe(true);
    expect(screen.getByText(/No challenge is being asked for/)).toBeTruthy();
    expect(screen.getByText(/give an intervention id, or the operation’s parameters/)).toBeTruthy();

    // Parameters alone are not enough: the binding digest covers the account too.
    fireEvent.change(screen.getByLabelText('operation parameters (JSON object)'), {
      target: { value: '{"account_id":"acct_1"}' },
    });
    expect(ask().disabled).toBe(true);
    expect(screen.getByText(/the account the operation applies to is empty/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText('scope (account), optional'), { target: { value: 'acct_1' } });
    expect(ask().disabled).toBe(false);
    expect(screen.queryByText(/No challenge is being asked for/)).toBeNull();
  });

  it('reports parameters that are not a JSON object instead of sending them', async () => {
    renderPage();
    await screen.findByText(/A proof can be minted/);

    fireEvent.change(screen.getByLabelText('operation parameters (JSON object)'), { target: { value: '[1,2]' } });

    // Twice, deliberately: the field's own problem banner, and the reason the
    // request button is closed. `getByText` throws "Found multiple elements".
    expect(screen.getAllByText(/must be a JSON object, not a list/).length).toBeGreaterThan(0);
    expect((screen.getByText('Request a challenge').closest('button') as HTMLButtonElement).disabled).toBe(true);
    expect(post).not.toHaveBeenCalled();
  });

  it('sends the parameters when no intervention id is given', async () => {
    route({ posts: { 'step-up/challenge': challenge() } });
    renderPage();
    await screen.findByText(/A proof can be minted/);

    bindTheOperation('parameters');
    screen.getByText('Request a challenge').closest('button')!.click();

    await waitFor(() => expect(post).toHaveBeenCalled());
    const [url, body] = post.mock.calls[0] as [
      string,
      { parameters?: Record<string, unknown>; intervention_id?: string; scope?: string },
    ];
    expect(url).toBe('/superadmin/step-up/challenge');
    expect(body.parameters).toEqual({ account_id: 'acct_1', position_id: 'pos_9' });
    expect(body.scope).toBe('acct_1');
    expect(body.intervention_id).toBeUndefined();
  });
});

// ── Verification: every failed check, by name ────────────────────────────────

describe('a refused verification', () => {
  it('names each failed check and shows the ledger it wrote', async () => {
    route({
      policy: policy({ emulated_path_enabled: true }),
      posts: {
        'step-up/challenge': challenge(),
        '/verify': refusal(
          [
            'frames_are_identical: every frame presented is the same frame repeated',
            'second_factor_missing: no TOTP code was presented with this challenge',
          ],
          { frames_seen: 3 },
        ),
      },
    });
    renderPage();
    // The emulated path is enabled by the policy fixture above, so the frame
    // source falls back to it on this camera-less host — the page's own path.
    await screen.findByText(/enabled by the deployment/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    await screen.findAllByText('chg_abc123');
    screen.getByText(/Capture 3 frames/).closest('button')!.click();
    await waitFor(() => expect(screen.getByText(/3 frame\(s\) captured/)).toBeTruthy());
    screen.getByText(/Verify and mint the proof/).closest('button')!.click();
    expect(await screen.findByText(/Refused — 2 check\(s\) failed/)).toBeTruthy();
    // The check name appears in the refusal list AND in the ledger row it wrote.
    expect(screen.getAllByText('frames_are_identical').length).toBeGreaterThan(0);
    expect(screen.getByText('second_factor_missing')).toBeTruthy();
    // The ledger the refusal wrote is readable from the page, and its failed rows
    // say what failed — the auditability half of the finding.
    expect(await screen.findByText(/frames_are_identical: every frame presented/)).toBeTruthy();
  });

  it('says no check ran when the request itself was refused, never “0 check(s) failed”', async () => {
    // Measured live: the challenge route answers a body with no binding with a
    // 400 carrying a *string* detail, and the page rendered it as "Refused — 0
    // check(s) failed" — which reads as "nothing was wrong" about a refusal that
    // was complete. The two shapes are different facts and say different things.
    route({
      posts: {
        'step-up/challenge': httpError(400, {
          detail: 'parameters are required when no intervention_id is given: a challenge is bound to the exact operation',
        }),
      },
    });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();

    expect(await screen.findByText(/no check ran: the request itself was rejected/)).toBeTruthy();
    expect(screen.getByText(/parameters are required when no intervention_id is given/)).toBeTruthy();
    expect(screen.queryByText(/0 check\(s\) failed/)).toBeNull();
  });

  it('renders a ledger whose proof field is null without taking the page down', async () => {
    // The live crash: `'proof_id' in null` threw inside the ledger card and the
    // whole page went with it — the policy card included, since React unmounts
    // the tree it cannot render. A null proof is a legitimate answer ("none has
    // been minted yet"), not a rendering problem.
    route({ posts: { 'step-up/challenge': challenge() } });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();

    expect(await screen.findByText(/the ledger holds no proof for this challenge/)).toBeTruthy();
    // The page is still whole: the policy card and the challenge card survived.
    expect(screen.getByText('Step-Up Authorization')).toBeTruthy();
    expect((await screen.findAllByText('chg_abc123')).length).toBeGreaterThan(0);
  });

  it('shows the proof reference when the ledger holds one', async () => {
    route({
      posts: { 'step-up/challenge': challenge() },
      gets: { attempts: ledger({ proof: { proof_id: 'proof_9f8e7d' } }) },
    });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();

    const card = (await screen.findByText('The attempt ledger')).closest('section')!;
    expect(await within(card).findByText('proof_9f8e7d')).toBeTruthy();
  });

  it('renders an unread ledger as unread, never as zero attempts', async () => {
    route({ posts: { 'step-up/challenge': challenge() }, gets: { attempts: new Error('503') } });
    renderPage();
    await screen.findByText(/A proof can be minted/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    expect(await screen.findByText(/attempt ledger could not be read/)).toBeTruthy();
    expect(screen.queryByText(/Attempts recorded/)).toBeNull();
  });
});

// ── The proof, and spending it ───────────────────────────────────────────────

describe('the proof', () => {
  const mintProof = async () => {
    route({
      policy: policy({ emulated_path_enabled: true }),
      posts: { 'step-up/challenge': challenge(), '/verify': { verified: true, proof } },
    });
    renderPage();
    await screen.findByText(/enabled by the deployment/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    await screen.findAllByText('chg_abc123');
    screen.getByText(/Capture 3 frames/).closest('button')!.click();
    await waitFor(() => expect(screen.getByText(/3 frame\(s\) captured/)).toBeTruthy());
    screen.getByText(/Verify and mint the proof/).closest('button')!.click();
    await screen.findByText('proof_9f8e7d');
  };

  it('is shown with its binding and its matcher kind, and is what enables execution', async () => {
    await mintProof();
    const proofCard = screen.getByText('The proof: single-use, bound to this operation').closest('section')!;
    expect(within(proofCard).getByText('trading.close_position')).toBeTruthy();
    expect(within(proofCard).getByText('emulated')).toBeTruthy();

    // The unapproved row cannot be executed even with a proof in hand.
    const pending = screen.getByText('Spend it: the operation it authorizes').closest('section')!;
    const rows = within(pending).getAllByRole('row') as HTMLElement[];
    const requestedRow = rows.find((r) => within(r).queryByText('itv_2'))!;
    expect((within(requestedRow).getByText(/Execute with proof/).closest('button') as HTMLButtonElement).disabled).toBe(true);
  });

  it('executes the approved operation with the proof reference it minted', async () => {
    const execution = {
      intervention_id: 'itv_1', state: 'executed', delivered: true, observed_closed: true,
      detail: 'the position is no longer in the account book',
    };
    route({
      policy: policy({ emulated_path_enabled: true }),
      posts: { 'step-up/challenge': challenge(), '/verify': { verified: true, proof }, '/execute': execution },
    });
    renderPage();
    await screen.findByText(/enabled by the deployment/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    await screen.findAllByText('chg_abc123');
    screen.getByText(/Capture 3 frames/).closest('button')!.click();
    await waitFor(() => expect(screen.getByText(/3 frame\(s\) captured/)).toBeTruthy());
    screen.getByText(/Verify and mint the proof/).closest('button')!.click();
    await screen.findByText('proof_9f8e7d');

    const pending = screen.getByText('Spend it: the operation it authorizes').closest('section')!;
    const approvedRow = (within(pending).getAllByRole('row') as HTMLElement[])
      .find((r) => within(r).queryByText('itv_1'))!;
    (within(approvedRow).getByText(/Execute with proof/).closest('button') as HTMLButtonElement).click();

    await waitFor(() => expect(post).toHaveBeenCalledTimes(3));
    const executeCall = post.mock.calls.find(([url]) => String(url).includes('/execute'))!;
    expect(executeCall[0]).toBe('/superadmin/trading/interventions/itv_1/execute');
    // The proof the operator minted, not an approval reference: the execute route
    // accepts either, and sending the wrong one would silently change the basis.
    expect(executeCall[1]).toEqual({ step_up_proof: 'proof_9f8e7d' });
    expect(await screen.findByText(/"observed_closed": true/)).toBeTruthy();
  });

  it('shows the execute route’s refusal when the operation is refused', async () => {
    route({
      policy: policy({ emulated_path_enabled: true }),
      posts: {
        'step-up/challenge': challenge(),
        '/verify': { verified: true, proof },
        '/execute': httpError(403, {
          detail: { gate: 'step_up_proof_required', detail: 'a proof is required in enforce mode' },
        }),
      },
    });
    renderPage();
    await screen.findByText(/enabled by the deployment/);
    bindTheOperation();
    screen.getByText('Request a challenge').closest('button')!.click();
    await screen.findAllByText('chg_abc123');
    screen.getByText(/Capture 3 frames/).closest('button')!.click();
    await waitFor(() => expect(screen.getByText(/3 frame\(s\) captured/)).toBeTruthy());
    screen.getByText(/Verify and mint the proof/).closest('button')!.click();
    await screen.findByText('proof_9f8e7d');

    const pending = screen.getByText('Spend it: the operation it authorizes').closest('section')!;
    const approvedRow = (within(pending).getAllByRole('row') as HTMLElement[])
      .find((r) => within(r).queryByText('itv_1'))!;
    (within(approvedRow).getByText(/Execute with proof/).closest('button') as HTMLButtonElement).click();

    expect(await screen.findByText(/Refused/)).toBeTruthy();
  });
});
