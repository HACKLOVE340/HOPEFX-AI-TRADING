// frontend/src/test/operative_surface_contract.test.tsx
//
// The operative surface, tested for the claims it makes rather than the pixels it
// draws.
//
// A superadmin can start real work from this panel, so three properties matter and
// each is asserted here against a mocked API:
//
//   1. An unconfigured deployment says so, with the remedy, and does not offer a
//      control that would fail.
//   2. The submit control cannot be pressed without an approval reference — the
//      backend refuses without one, so a page that let an operator press it would
//      be offering an action whose only outcome is a refusal.
//   3. A refusal is rendered as the refusal it is, naming the gate; and a job that
//      ended unobserved is shown as unknown, never rounded to failed or done.

import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { OperativeCatalog } from '../hooks/useApi';

const inventory = {
  adapters: [
    {
      adapter_id: 'hopefx.job_runner',
      adapter_version: '1.0.0',
      brand: 'HOPEFX',
      model: 'Bounded job runner',
      transports: ['https'],
      regions: [],
      certification: 'service_verified',
      certification_evidence: ['ai/job_runner_client.py'],
      firmware_proven: ['hopefx-job-runner/1.0'],
      operations: [
        {
          operation: 'submit_job',
          authority: 'control',
          requires_observation_to_complete: true,
          reversible: false,
          deadline_ms: 900000,
          parameters: [
            { name: 'job_type', type: 'enum', required: true, choices: ['report'], minimum: null, maximum: null, unit: null },
            { name: 'approval_ref', type: 'str', required: true, choices: [], minimum: null, maximum: null, unit: null },
          ],
        },
      ],
      limitations: ['Not deployed in this repository'],
    },
    {
      adapter_id: 'tesla.fleet.vehicle',
      adapter_version: '0.1.0',
      brand: 'Tesla',
      model: 'Vehicle (spec only)',
      transports: ['https'],
      regions: [],
      certification: 'spec_only',
      certification_evidence: [],
      firmware_proven: [],
      operations: [],
      limitations: ['No adapter has driven this vehicle'],
    },
  ],
  counts: { adapters: 2, proven_on_hardware: 0, proven_against_a_service: 1, simulator_only: 0, documented_only: 1 },
  note: 'A documented interface is not a working one.',
};

const configuredCatalog: OperativeCatalog = {
  executor: 'job_runner',
  configured: true,
  reason: null,
  runner_version: 'hopefx-job-runner/1.0',
  job_types: {
    declared_by_the_runner_contract: ['report', 'backtest', 'test_suite', 'docs_check'],
    offered_by_the_live_runner: ['report', 'test_suite'],
  },
  approval_required: true,
  approval_note: 'Every job must name the approval it is traceable to. The runner requires it and this surface will not invent one.',
  environment: 'paper',
  network: 'disabled',
  remedy: null,
};

const unconfiguredCatalog: OperativeCatalog = {
  ...configuredCatalog,
  configured: false,
  executor: 'refusing',
  runner_version: null,
  reason: 'no job runner is configured for this deployment',
  job_types: { declared_by_the_runner_contract: ['report'], offered_by_the_live_runner: null },
  remedy: 'Set AI_JOB_RUNNER_URL, AI_JOB_RUNNER_SECRET, and a 40-character lowercase hex AI_JOB_RUNNER_EXPECTED_COMMIT to a reviewed runner and restart; until then this deployment can describe and refuse, but not operate.',
};

let catalog: OperativeCatalog = configuredCatalog;

const submitJob = vi.fn();
const cancelJob = vi.fn();

const ledgerSummary = {
  operations_observed: 1,
  operations: [
    {
      adapter_id: 'hopefx.job_runner',
      operation: 'submit_job',
      observed_total: 3,
      completed: 2,
      failed: 0,
      unknown: 1,
      refused: 0,
      completion_rate: 0.667,
      authorization_effect: 'none — the ledger reports, and only a person or a proven certification authorizes',
    },
  ],
  note: 'This is a record of what was operated and how it ended. It is not a coverage claim about any device, and it is not an authorization input.',
};

vi.mock('../hooks/useApi', () => ({
  devicesApi: {
    inventory: () => Promise.resolve({ data: inventory }),
    operativeCatalog: () => Promise.resolve({ data: catalog }),
    actions: () => Promise.resolve({
      data: {
        actions: [
          {
            action_id: 'act-live',
            device_id: 'runner:jobs',
            operation: 'submit_job',
            state: 'sent',
            refusal: null,
            refusal_reasons: [],
            job_id: 'job-live-9',
            proposed_at: '2026-10-13T09:05:00Z',
            observations: [],
            history: [{ state: 'sent', reason: 'handed to the executor', at: '2026-10-13T09:05:01Z' }],
          },
          {
            action_id: 'act-1',
            device_id: 'runner:jobs',
            operation: 'submit_job',
            state: 'unknown',
            refusal: null,
            refusal_reasons: [],
            job_id: 'job-abc-1',
            proposed_at: '2026-10-13T09:00:00Z',
            observations: [],
            history: [{ state: 'acknowledged', reason: 'accepted', at: '2026-10-13T09:00:01Z' }],
          },
        ],
        total: 1,
        scope: 'Actions taken since this process started.',
      },
    }),
    submitJob: (...args: unknown[]) => submitJob(...args),
    cancelJob: (...args: unknown[]) => cancelJob(...args),
    ledger: () => Promise.resolve({ data: ledgerSummary }),
    action: vi.fn(),
    capability: vi.fn(),
  },
}));

vi.mock('../hooks/usePolling', () => ({ usePolling: () => undefined }));

import DevicesSection from '../pages/superadmin/DevicesSection';

const renderSection = () => render(<DevicesSection />);

beforeEach(() => {
  catalog = configuredCatalog;
  submitJob.mockReset();
  cancelJob.mockReset();
});

describe('the operative surface', () => {
  it('cannot be submitted without an approval reference, and says why', async () => {
    renderSection();
    const submit = await screen.findByRole('button', { name: /submit job/i });
    expect(submit).toBeDisabled();

    await userEvent.selectOptions(await screen.findByLabelText(/job type/i), 'report');
    expect(submit).toBeDisabled();
    expect(screen.getByText(/an approval reference is required/i)).toBeTruthy();

    await userEvent.type(screen.getByLabelText(/approval reference/i), 'APR-2026-1013-001');
    await waitFor(() => expect(submit).toBeEnabled());
  });

  it('offers only the job types the live runner lists, not the union with the contract', async () => {
    renderSection();
    const select = await screen.findByLabelText(/job type/i);
    const values = within(select).getAllByRole('option').map(o => o.getAttribute('value'));
    expect(values).toContain('report');
    expect(values).toContain('test_suite');
    // Declared by the contract but absent from the live runner's own list: offering
    // it would be offering a value the runner refuses.
    expect(values).not.toContain('backtest');
  });

  it('arms the action before submitting, and submits with the reference', async () => {
    submitJob.mockResolvedValue({ data: { state: 'completed', statement: 'job_state is succeeded' } });
    renderSection();
    await userEvent.selectOptions(await screen.findByLabelText(/job type/i), 'report');
    await userEvent.type(screen.getByLabelText(/approval reference/i), 'APR-7');
    await userEvent.click(screen.getByRole('button', { name: /submit job/i }));

    const dialog = await screen.findByText(/submit this job\?/i);
    expect(dialog).toBeTruthy();
    expect(submitJob).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: /^submit$/i }));
    await waitFor(() => expect(submitJob).toHaveBeenCalledWith({ job_type: 'report', approval_ref: 'APR-7' }));
  });

  it('renders a refusal as the refusal it is, naming the gate', async () => {
    submitJob.mockRejectedValue({
      response: {
        data: {
          detail: {
            refusal: 'approval_reference_required',
            state: 'proposed',
            refusal_reasons: [
              'an approval reference is required and none was supplied. The runner asks for one so a job can be traced to the decision that authorized it, and inventing a placeholder would defeat exactly that.',
            ],
            outcome: { state: 'not_configured', notes: 'nothing was attempted' },
          },
        },
      },
    });
    renderSection();
    await userEvent.selectOptions(await screen.findByLabelText(/job type/i), 'report');
    await userEvent.type(screen.getByLabelText(/approval reference/i), 'APR-8');
    await userEvent.click(screen.getByRole('button', { name: /submit job/i }));
    await userEvent.click(await screen.findByRole('button', { name: /^submit$/i }));

    const refusal = await screen.findByTestId('operative-refusal');
    expect(refusal.getAttribute('data-refusal')).toBe('approval_reference_required');
    expect(within(refusal).getByText(/state proposed/i)).toBeTruthy();
    expect(within(refusal).getByText(/nothing was attempted/i)).toBeTruthy();
    expect(within(refusal).getByText(/inventing a placeholder would defeat exactly that/i)).toBeTruthy();
  });

  it('shows an unconfigured deployment with its remedy instead of an empty control', async () => {
    catalog = unconfiguredCatalog;
    renderSection();
    const notice = await screen.findByTestId('devices-section').then(() => screen.getByText(/not configured to operate/i));
    expect(notice).toBeTruthy();
    expect(screen.getByText(/AI_JOB_RUNNER_URL/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /submit job/i })).toBeNull();
    // The controls are absent, not disabled: an operator cannot press a button
    // whose only outcome is a refusal.
    expect(screen.queryByLabelText(/job type/i)).toBeNull();
  });

  it('shows a job that ended unobserved as unknown, with the meaning spelled out', async () => {
    renderSection();
    const row = await screen.findByText('Unknown');
    expect(row).toBeTruthy();
    expect(screen.getByText(/nothing observed the result; it may have happened/i)).toBeTruthy();
    // 'Failed' now appears as the ledger's column header, so the assertion is about
    // the state *cells*: no cell may read failed for an action that was never
    // observed.
    const failed = screen.queryAllByText('Failed');
    expect(failed.every(el => el.tagName === 'TH')).toBe(true);
  });

  it('labels every adapter by the evidence that exists for it', async () => {
    renderSection();
    // The tiles carry these words too, so the assertion is about presence in the
    // adapter list — scoped by counting, since both are legitimate occurrences.
    expect((await screen.findAllByText('Proven against a live service')).length).toBeGreaterThan(0);
    expect(screen.getAllByText('Documented only').length).toBeGreaterThan(0);
    expect(screen.getByText(/No adapter has driven this vehicle/i)).toBeTruthy();
    expect(screen.getByText(/A documented interface is not a working one/i)).toBeTruthy();
  });

  it('shows what has been operated, and says the rates authorize nothing', async () => {
    renderSection();
    const record = await screen.findAllByText('submit_job');
    expect(record.length).toBeGreaterThan(0);
    expect(screen.getByText('hopefx.job_runner')).toBeTruthy();
    const authorization = screen.getByTestId('ledger-authorization');
    expect(authorization.textContent).toContain('none');
    expect(screen.getByText(/not an authorization input/i)).toBeTruthy();
  });

  it('offers cancellation only for a job still in flight, and says it is not a rollback', async () => {
    cancelJob.mockResolvedValue({
      data: {
        job_id: 'job-live-9',
        note: 'Cancellation is not a rollback. Anything the job already produced or recorded remains; this only asks the runner to stop continuing it.',
      },
    });
    renderSection();

    // Two actions are in the fixture: one `sent` with a job id, one `unknown`.
    // The drill-down is what reveals the control, so open the in-flight row first.
    await userEvent.click(await screen.findByText('Sent'));
    const cancel = await screen.findByRole('button', { name: /cancel job job-live-9/i });
    await userEvent.click(cancel);
    await waitFor(() => expect(cancelJob).toHaveBeenCalledWith('job-live-9'));
    await screen.findByText(/Cancellation is not a rollback/i);

    // The unobserved action offers nothing to cancel: `unknown` is terminal here,
    // because a job whose end was never observed cannot be addressed by id from
    // this page with any confidence about what the runner still holds.
    await userEvent.click(screen.getByText('Unknown'));
    expect(screen.queryByRole('button', { name: /cancel job/i })).toBeNull();
  });
});
