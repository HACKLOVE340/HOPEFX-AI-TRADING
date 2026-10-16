/**
 * The AI Operations screen: what it shows, and the distinctions it must never blur.
 *
 * The router half is tested in `tests/unit/test_ai_operations_surface_api.py`.
 * What is tested here is the rendering, and specifically the four ways a control
 * panel lies to the person operating it:
 *
 *   * **approved is not executed** — an approved task must not render as done, and
 *     an execute control must be unavailable (with the reason) until the server's
 *     own status says the plan was approved. Counting them together is how a
 *     queue looks empty when it is full;
 *   * **the dangerous action is armed, not clicked** — `Execute` stays disabled
 *     until the exact confirmation phrase is typed, and the phrase that goes to
 *     the server is the one the server requires;
 *   * **a proposal with no validation has no verdict** — an empty validations
 *     list must say so, and a validation must render each check as an
 *     observation rather than a badge;
 *   * **an eval that was never run is not a score** — the panel says no score
 *     exists rather than showing zero.
 *
 * And one rule that applies everywhere: a refusal from the API is displayed in
 * the platform's own words, not swallowed into an empty table.
 */
import React from 'react';
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest';
import { render, screen, cleanup, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

// `vi.mock` is hoisted above this file's imports, so the mock object has to exist
// before them — `vi.hoisted` is the only place a factory can reach it.
const safePlatformApi = vi.hoisted(() => ({
  overview: vi.fn(),
  tasks: vi.fn(),
  createTask: vi.fn(),
  planTask: vi.fn(),
  approveTask: vi.fn(),
  executeTask: vi.fn(),
  cancelTask: vi.fn(),
  delegateTask: vi.fn(),
  requestResearch: vi.fn(),
  proposals: vi.fn(),
  createProposal: vi.fn(),
  decideProposal: vi.fn(),
  checkpointProposal: vi.fn(),
  validateProposal: vi.fn(),
  executeProposal: vi.fn(),
  rollbackProposal: vi.fn(),
  runEvals: vi.fn(),
  diagnostics: vi.fn(),
  models: vi.fn(),
  modelRoutes: vi.fn(),
  routeModel: vi.fn(),
  resolveConflict: vi.fn(),
  proposeUpgrade: vi.fn(),
}));

vi.mock('../hooks/useApi', () => ({
  safePlatformApi,
  // The shared AI identity banner mounts ModelRouteBadge, which reads the
  // assistant route status. Declared so the page's full surface is mocked.
  aiAssistantApi: {
    // Rejecting (not ready:false) keeps the badge's rendered form role-less, so
    // this file's [role='alert'|'status'] selector still finds the page's OWN banner.
    status: () => Promise.reject(new Error('routing status not mocked here')),
  },
}));
// The page polls every 15 s; a real interval in a test is a flaky test.
vi.mock('../hooks/usePolling', () => ({ usePolling: () => undefined }));

import { AIOperations } from '../pages/AIOperations';

const ok = <T,>(data: T) => Promise.resolve({ data });

const OVERVIEW = {
  paper_mode: true,
  human_approval_required: true,
  pending_proposals: 1,
  agents: [],
  models: [],
  capabilities: { external_read: true, external_write: false, live_trading: false, self_modify: false },
};

const task = (over: Record<string, unknown> = {}) => ({
  id: 'task-1',
  prompt: 'Review the failed settlement batch',
  requested_agents: [],
  allow_external_read: false,
  status: 'awaiting_human_review',
  created_by: 'operator@hopefx.io',
  created_at: '2026-10-14T00:00:00Z',
  plan: {
    id: 'plan-1', summary: 'Inspect the batch', steps: ['Read the batch', 'Report findings'],
    tools: ['assistant.platform_status'], external_sources: [], status: 'awaiting_human_review',
    requires_approval: true, side_effects: 'blocked',
  },
  events: [{ type: 'task_created', actor: 'operator@hopefx.io' }],
  ...over,
});

const proposal = (over: Record<string, unknown> = {}) => ({
  id: 'proposal-1',
  title: 'Repair the feed watchdog',
  kind: 'repair',
  scope: 'data_layer',
  reason: 'The watchdog missed three restarts.',
  status: 'pending',
  expires_at: '2026-10-15T00:00:00Z',
  rollback_plan: 'Restore the last known-good checkpoint and re-run health gates.',
  checkpoints: [],
  validations: [],
  ...over,
});

function mockLoad(tasks: unknown[], proposals: unknown[] = [proposal()], routes: unknown[] = []) {
  safePlatformApi.tasks.mockImplementation(() => ok({ items: tasks, side_effects: 'blocked_until_human_approval' }));
  safePlatformApi.proposals.mockImplementation(() => ok({ items: proposals, approval_required: true }));
  safePlatformApi.overview.mockImplementation(() => ok(OVERVIEW));
  safePlatformApi.modelRoutes.mockImplementation(() => ok({ items: routes, status: routes.length ? 'pending_health_check' : 'unconfigured' }));
}

const renderPage = () =>
  render(
    <MemoryRouter>
      <AIOperations />
    </MemoryRouter>,
  );

beforeEach(() => {
  vi.clearAllMocks();
  mockLoad([task()]);
});

afterEach(() => cleanup());

describe('AI Operations — approval is not execution', () => {
  it('counts awaiting review, approved-not-executed and executed separately', async () => {
    mockLoad([
      task({ id: 'a', status: 'awaiting_human_review' }),
      task({ id: 'b', status: 'approved_for_restricted_execution' }),
      task({ id: 'c', status: 'completed_reviewable_run', last_execution: { status: 'completed_read_only_run', mode: 'dry_run', elapsed_s: 1 } }),
    ]);
    renderPage();
    await waitFor(() => expect(screen.getByText('AI Operations')).toBeTruthy());
    const awaiting = (await screen.findByText('Tasks awaiting review')).closest('div')!;
    expect(within(awaiting.parentElement!).getByText('1')).toBeTruthy();
    expect(screen.getByText('Approved, not executed')).toBeTruthy();
    // The hint is the rule, printed where the number is: a human said yes and
    // nothing has run.
    expect(screen.getByText('a human said yes; nothing has run')).toBeTruthy();
    expect(screen.getByText('Execution runs recorded')).toBeTruthy();
  });

  it('refuses to offer Execute on a task whose plan is only awaiting review', async () => {
    renderPage();
    const row = (await screen.findByText('Review the failed settlement batch')).closest('tr')!;
    const execute = within(row).getByRole('button', { name: /Execute task task-1/i });
    expect((execute as HTMLButtonElement).disabled).toBe(true);
    expect(execute.getAttribute('title')).toBe('Execution requires an approved plan first');
  });

  it('offers Execute only on an approved task, and keeps it disarmed until the phrase is typed', async () => {
    mockLoad([task({ status: 'approved_for_restricted_execution' })]);
    renderPage();
    const row = (await screen.findByText('Review the failed settlement batch')).closest('tr')!;
    const execute = within(row).getByRole('button', { name: /Execute task task-1/i });
    expect((execute as HTMLButtonElement).disabled).toBe(false);

    await userEvent.click(execute);
    const phrase = await screen.findByLabelText('Execution confirmation');
    const confirm = screen.getByRole('button', { name: /Execute approved plan/i });
    expect((confirm as HTMLButtonElement).disabled).toBe(true);

    await userEvent.type(phrase, 'EXECUTE APPROVED PLAN');
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));

    safePlatformApi.executeTask.mockImplementation(() => ok({ task: task(), execution: {}, message: 'done' }));
    await userEvent.click(confirm);
    await waitFor(() => expect(safePlatformApi.executeTask).toHaveBeenCalledTimes(1));
    expect(safePlatformApi.executeTask.mock.calls[0]![0]).toMatchObject({
      task_id: 'task-1', confirmation: 'EXECUTE APPROVED PLAN', mode: 'dry_run',
    });
  });

  it('records an approval without executing anything', async () => {
    safePlatformApi.approveTask.mockImplementation(() => ok({ task: task(), message: 'Human approval recorded.' }));
    renderPage();
    const row = (await screen.findByText('Review the failed settlement batch')).closest('tr')!;
    await userEvent.click(within(row).getByRole('button', { name: /^Approve$/i }));
    await waitFor(() => expect(safePlatformApi.approveTask).toHaveBeenCalledWith('task-1'));
    expect(safePlatformApi.executeTask).not.toHaveBeenCalled();
  });

  it('shows a refusal in the platform’s own words instead of an empty table', async () => {
    safePlatformApi.approveTask.mockImplementation(() =>
      Promise.reject({ response: { data: { detail: 'Task has no reviewable plan' }, status: 409 } }),
    );
    renderPage();
    const row = (await screen.findByText('Review the failed settlement batch')).closest('tr')!;
    await userEvent.click(within(row).getByRole('button', { name: /^Approve$/i }));
    const banner = await screen.findByText(/Task has no reviewable plan/);
    expect(banner.textContent).toContain('Task has no reviewable plan');
    // …and it must announce itself as a failure. The banner takes an explicit
    // `ok` flag for exactly this reason: inferring failure from the wording of
    // the server's `detail` renders "Insufficient permissions" green, identically
    // to success. Asserting only the text left that flag unchecked — injecting
    // `ok: true` kept this test green.
    expect(banner.closest('[role]')!.getAttribute('role')).toBe('alert');
    // The task is still listed: a refused action changed nothing.
    expect(screen.getByText('Review the failed settlement batch')).toBeTruthy();
  });

  it('says a task with no plan has no plan — it does not render an empty plan', async () => {
    mockLoad([task({ status: 'planning', plan: null })]);
    renderPage();
    await userEvent.click(await screen.findByText('Review the failed settlement batch'));
    expect(await screen.findByText(/No plan has been recorded for this task/)).toBeTruthy();
    expect(screen.getByText(/never run/)).toBeTruthy();
  });
});

describe('AI Operations — proposals, validation and the eval gate', () => {
  it('will not let a proposal be filed without a rollback plan of its own', async () => {
    renderPage();
    const propose = await screen.findByRole('button', { name: /^Propose$/i });
    await userEvent.type(screen.getByLabelText('proposal title'), 'Repair the watchdog');
    await userEvent.type(screen.getByLabelText('proposal scope'), 'data_layer');
    await userEvent.type(screen.getByLabelText('proposal reason'), 'It missed three restarts.');
    expect((propose as HTMLButtonElement).disabled).toBe(true);
    // The server's own default is refused by the validator as no plan at all, so
    // the form does not pre-fill it and does not accept an empty one.
    await userEvent.type(screen.getByLabelText('rollback plan'), 'Restore the watchdog config and replay an hour of feeds.');
    await waitFor(() => expect((propose as HTMLButtonElement).disabled).toBe(false));
  });

  it('says a proposal with no validation has no verdict', async () => {
    renderPage();
    await userEvent.click(await screen.findByText('Repair the feed watchdog'));
    expect(await screen.findByText('Nothing has been validated. A proposal with no validation has no verdict — it is not a passing one.')).toBeTruthy();
  });

  it('says when a pending proposal is waiting on a second approver', async () => {
    mockLoad([task()], [proposal({ quorum_pending: 'awaiting_superadmin_approval' })]);
    renderPage();
    expect(await screen.findByText('awaiting_superadmin_approval')).toBeTruthy();
  });

  it('renders a validation as its checks, each one an observation', async () => {
    mockLoad([task()], [proposal({
      status: 'approved_pending_execution',
      checkpoints: [{ id: 'checkpoint-1' }],
      validations: [{
        id: 'validation-1', environment: 'paper', status: 'passed',
        checks: { secrets_redacted: true, live_trading_disabled: true, rollback_checkpoint_planned: false },
        validated_by: 'reviewer@hopefx.io', validated_at: '2026-10-14T00:00:00Z',
      }],
    })]);
    renderPage();
    await userEvent.click(await screen.findByText('Repair the feed watchdog'));
    expect(await screen.findByText('secrets_redacted')).toBeTruthy();
    expect(screen.getByText('live_trading_disabled')).toBeTruthy();
    const row = screen.getByText('rollback_checkpoint_planned').closest('tr')!;
    expect(within(row).getByText('false')).toBeTruthy();
  });

  it('will not execute a proposal until the phrase the server requires is typed', async () => {
    mockLoad([task()], [proposal({ status: 'approved_pending_execution', checkpoints: [{ id: 'c1' }] })]);
    renderPage();
    await userEvent.click(await screen.findByText('Repair the feed watchdog'));
    const confirm = await screen.findByRole('button', { name: /Execute in sandbox/i });
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('Proposal execution confirmation'), 'EXECUTE APPROVED PROPOSAL');
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
  });

  it('shows no score before an eval has been run, and the gate reason after', async () => {
    renderPage();
    expect(await screen.findByText('Run the eval suite to measure the canary gate. No score is shown because none exists yet.')).toBeTruthy();
    expect(screen.queryByText('0 / 0')).toBeNull();

    safePlatformApi.runEvals.mockImplementation(() => ok({
      score: 0.83, total: 12, passed: 10, failed_case_ids: ['case-3', 'case-7'],
      ran_at: '2026-10-14T00:00:00Z', canary_promotion_allowed: false,
      gate_reason: 'two cases failed; canary promotion stays closed',
    }));
    await userEvent.click(screen.getByRole('button', { name: /Run evals/i }));
    expect(await screen.findByText(/two cases failed; canary promotion stays closed/)).toBeTruthy();
    expect(screen.getByText('refused')).toBeTruthy();
    expect(screen.getByText('case-3, case-7')).toBeTruthy();
  });

  it('states what the deployment permits rather than implying it', async () => {
    renderPage();
    const heading = await screen.findByText('What this deployment permits');
    const panel = heading.closest('section')!;
    const liveRow = within(panel).getByText('live trading').closest('tr')!;
    expect(within(liveRow).getByText('not permitted')).toBeTruthy();
    const paperRow = within(panel).getByText('paper mode').closest('tr')!;
    expect(within(paperRow).getByText('paper')).toBeTruthy();
  });
});

describe('AI Operations — one queue, two populations', () => {
  const observation = {
    id: 'observation-system_ops-resource_pressure-1',
    title: '[warning] system_ops: resource_pressure',
    kind: 'observation',
    scope: 'system_ops',
    reason: 'cpu is at 100%',
    status: 'pending',
    created_by: 'awareness:system_ops',
    created_at: '2026-10-14T00:00:00Z',
    rollback_plan: 'Not applicable — nothing was changed.',
    checkpoints: [],
    validations: [],
    // No `expires_at`: the producer does not set one.
  };

  it('offers triage for a noticed condition and no change lifecycle', async () => {
    mockLoad([task()], [observation]);
    renderPage();
    const row = (await screen.findByText('[warning] system_ops: resource_pressure')).closest('tr')!;
    expect(within(row).getByText('noticed, not proposed')).toBeTruthy();
    expect(within(row).getByText(/raised by awareness:system_ops/)).toBeTruthy();
    // The four controls that act on a prepared change are not there, because the
    // server refuses every one of them for a row with no change.
    for (const label of ['Checkpoint', 'Validate', 'Roll back']) {
      expect(within(row).queryByRole('button', { name: label })).toBeNull();
    }
    expect(within(row).getByText(/no change here to validate, checkpoint, execute or roll back/)).toBeTruthy();
    // Triage stays: one person reads it and records that they did.
    const acknowledge = within(row).getByRole('button', { name: /Acknowledge/i });
    safePlatformApi.decideProposal.mockImplementation(() => ok({ proposal: observation, message: 'Approval recorded.' }));
    await userEvent.click(acknowledge);
    await waitFor(() => expect(safePlatformApi.decideProposal).toHaveBeenCalledWith(expect.objectContaining({
      proposal_id: 'observation-system_ops-resource_pressure-1', decision: 'approve',
    })));
  });

  it('counts open changes and untriaged observations separately', async () => {
    mockLoad([task()], [observation, proposal()]);
    renderPage();
    expect(await screen.findByText('Proposed changes open')).toBeTruthy();
    expect(screen.getByText('Observations awaiting triage')).toBeTruthy();
    expect(screen.getByText('a person prepared these, awaiting a decision')).toBeTruthy();
    expect(screen.getByText(/noticed by a department, not proposed · 2 row\(s\) in the queue/)).toBeTruthy();
  });

  it('keeps the change lifecycle for a prepared change in the same queue', async () => {
    mockLoad([task()], [proposal()]);
    renderPage();
    const row = (await screen.findByText('Repair the feed watchdog')).closest('tr')!;
    expect(within(row).getByText('proposed change')).toBeTruthy();
    expect(within(row).getByRole('button', { name: 'Checkpoint' })).toBeTruthy();
    expect(within(row).getByRole('button', { name: 'Validate' })).toBeTruthy();
    expect(within(row).getByRole('button', { name: /Approve proposal/i })).toBeTruthy();
  });
});

describe('AI Operations — routing, disagreement and upgrades', () => {
  const route = {
    role: 'reasoning', model_id: 'gateway/hope-1', status: 'pending_health_check',
    reason: 'Default reasoning role', changed_by: 'superadmin@hopefx.io', changed_at: '2026-10-14T00:00:00Z',
  };

  it('records no route it was not asked to record, and refuses a model outside the namespaces', async () => {
    renderPage();
    const record = await screen.findByRole('button', { name: /Record route/i });
    // Nothing typed: the form will not submit.
    expect((record as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('route model'), 'not-a-namespace/model');
    await userEvent.type(screen.getByLabelText('route reason'), 'because');
    expect((screen.getByRole('button', { name: /Record route/i }) as HTMLButtonElement).disabled).toBe(false);

    const refusal = 'Model must use an approved provider namespace';
    safePlatformApi.routeModel.mockImplementation(() =>
      Promise.reject({ response: { data: { detail: refusal }, status: 400 } }));
    await userEvent.click(screen.getByRole('button', { name: /Record route/i }));
    const banner = await screen.findByText(new RegExp(refusal));
    expect(banner.closest('[role]')!.getAttribute('role')).toBe('alert');
  });

  it('shows a recorded route as pending a health check rather than healthy', async () => {
    mockLoad([task()], [proposal()], [route]);
    renderPage();
    const row = (await screen.findByText('gateway/hope-1')).closest('tr')!;
    expect(within(row).getByText('pending_health_check')).toBeTruthy();
    // Nothing has measured it, so nothing may say it works.
    expect(within(row).queryByText(/healthy/i)).toBeNull();
  });

  it('renders an unresolved disagreement as unresolved, with the server\u2019s own reason, not as a success', async () => {
    mockLoad([task()], [proposal()]);
    const result = {
      subject: 'Is the feed stale?',
      outcome: 'unresolved',
      leading: null,
      unresolved_reason: 'The strongest side carries a weight of only 0.20. Nothing here rests on evidence solid or fresh enough to decide on.',
      at: '2026-10-14T00:00:00Z',
      weights: { stale: 0.2, fresh: 0.2 },
      positions: [
        {
          agent: 'data-agent', stance: 'stale', argument: 'The feed stopped.', weight: 0.2,
          unsupported: false, all_stale: true,
          evidence: [{ claim: 'no ticks for 40m', source: 'metric:feed_lag', quality: 'measured', weight: 1, stale: true, unmeasured_age: '' }],
        },
        {
          agent: 'ops-agent', stance: 'fresh', argument: 'The lag is a display artefact.', weight: 0,
          unsupported: true, all_stale: false, evidence: [],
        },
      ],
    };
    safePlatformApi.resolveConflict.mockImplementation(() => ok({ result, resolved_by: 'superadmin@hopefx.io', side_effects: 'none' }));
    renderPage();
    await screen.findByText('A disagreement between agents');
    await userEvent.type(screen.getByLabelText('conflict subject'), 'Is the feed stale?');
    for (const [index, [agent, stance, argument]] of ([
      ['data-agent', 'stale', 'The feed stopped.'],
      ['ops-agent', 'fresh', 'The lag is a display artefact.'],
    ] as const).entries()) {
      await userEvent.type(screen.getByLabelText(`position ${index + 1} agent`), agent);
      await userEvent.type(screen.getByLabelText(`position ${index + 1} stance`), stance);
      await userEvent.type(screen.getByLabelText(`position ${index + 1} argument`), argument);
    }
    await userEvent.click(screen.getByRole('button', { name: /Weigh the positions/i }));

    const block = await waitFor(() => document.querySelector('[data-block="conflict-result"]')!);
    expect(within(block as HTMLElement).getByText('unresolved')).toBeTruthy();
    // The reason is the platform's own sentence, not a paraphrase.
    expect(within(block as HTMLElement).getByText(/carries a weight of only 0\.20/)).toBeTruthy();
    // A position with no evidence says so rather than reading as zero.
    expect(within(block as HTMLElement).getByText(/no evidence was offered — unsupported, not scored/)).toBeTruthy();
    expect(within(block as HTMLElement).getByText(/aged out of its window/)).toBeTruthy();
    // And the banner does not dress it as a success.
    const banner = document.querySelector("[role='alert'], [role='status']")!;
    expect(banner.getAttribute('role')).toBe('alert');
  });

  it('will not file an upgrade without a compatibility check and a migration plan', async () => {
    renderPage();
    await screen.findByText('Versioned upgrades');
    const file = screen.getByRole('button', { name: /File the upgrade proposal/i }) as HTMLButtonElement;
    expect(file.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('upgrade component'), 'data_layer');
    await userEvent.type(screen.getByLabelText('upgrade target'), '1.4.2');
    expect(file.disabled).toBe(true);             // checks still missing
    await userEvent.type(screen.getByLabelText('upgrade compatibility checks'), 'schema forward-compatible');
    expect(file.disabled).toBe(true);             // migration plan still missing
    await userEvent.type(screen.getByLabelText('upgrade migration plan'), 'Run the additive migration, then the replay.');
    expect(file.disabled).toBe(false);

    safePlatformApi.proposeUpgrade.mockImplementation(() => ok({
      proposal: proposal({ id: 'upgrade-9', kind: 'upgrade', title: 'Upgrade data_layer to 1.4.2' }),
      message: 'Upgrade proposal created. Compatibility checks and human approvals are required before any execution.',
    }));
    await userEvent.click(file);
    await waitFor(() => expect(safePlatformApi.proposeUpgrade).toHaveBeenCalledWith({
      component: 'data_layer',
      target: '1.4.2',
      compatibility_checks: ['schema forward-compatible'],
      migration_plan: 'Run the additive migration, then the replay.',
    }));
    expect(await screen.findByText(/upgrade-9 filed/)).toBeTruthy();
  });
});
