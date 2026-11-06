import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { GovernedActionPanel } from '../components/ai/GovernedActionPanel';
import { aiCoreApi } from '../hooks/useApi';
import { useStore } from '../store';
import type { DefensiveIntelligenceData } from '../components/ai/DefensiveIntelligencePanel';
import { currentSpeech, resetSpeechBus } from '../hub/speechBus';
import { resetVoicePlayback } from '../hub/voicePlayback';

const data = {
  status: 'degraded', evidence: { source: 'ai-core-live-read-surface', observed_at: 1, retrieved_at: 1, freshness: 'request-time', confidence: 'bounded', status: 'degraded', digest: null },
  detectors: [], capabilities: { total: 1, live: 0, staged: 1, planned: 0, verified: 0, checked: 1, discrepancies: [], readiness_measured: 0, readiness_unknown_reachability: 1 },
  agent: { scope: 'defensive', tools: ['inspect_evidence'], external_execution: 'refused', human_approval_required: true, max_steps: 3, timeout_s: 30, limits_status: 'measured' }, decisions: { side_effects: 'none', promotion: 'gated', refusal_boundary: 'no external target execution' }, unmeasured: [{ metric: 'calibration', reason: 'no window' }], proof: { automated: [], static: [], runtime: [], unverified: [] },
} as DefensiveIntelligenceData;

const SOURCE_REVISION = '2412e62056a82a0048049c63861196cc15131621';
const RUNNER_COMMIT = '0123456789abcdef0123456789abcdef01234567';
const ALLOWLIST_SHA256 = 'bf0a45c36617448341065c4361bfc39ff46ec393f6579ae7da22786fb4afb827';
const SOURCE_TREE_SHA256 = 'bf916e61c0288b22dbe743955c3f6a816d9e0935130aad255058c8d77257976e';
const SNAPSHOT_SHA256 = 'ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578';
const catalog = {
  jobs: [],
  runtime: { configured: true, available: true },
  trust_root: { type: 'runner_commit_pinned_digest_allowlist', version: 1, allowlist_sha256: ALLOWLIST_SHA256, runner_commit: RUNNER_COMMIT },
  execution_kits: [
    { job_type: 'report', kit_id: 'report:v1.0.0', source_revision: SOURCE_REVISION, source_tree_sha256: SOURCE_TREE_SHA256, snapshot_sha256: SNAPSHOT_SHA256, handler_sha256: '243adda9d14c65ba2073a0ddff2ab42605de7179dbf71009be610472c1976dde', contract_sha256: '43bb78b59f4a11bc29d3953d21fab18141a8640094a47e6b85c85a53664c63bd', artifact_name: 'report-result.json', snapshot_id: 'synthetic-demo-v1', classification: 'synthetic', parameters: { periods: 12 } },
    { job_type: 'backtest', kit_id: 'backtest:v1.0.0', source_revision: SOURCE_REVISION, source_tree_sha256: SOURCE_TREE_SHA256, snapshot_sha256: SNAPSHOT_SHA256, handler_sha256: '98ad1dac0906d8ac782ebbf940507714f5a96988e64b79a91269b9a9cc2cfc45', contract_sha256: '477d46459eb4a3d8c055497f3f2b2eb8e7835e01b8dbf4a0db107f2d8b7061b9', artifact_name: 'backtest-result.json', snapshot_id: 'synthetic-demo-v1', classification: 'synthetic', parameters: { lookback: 3, fee_rate: 0.001 } },
    { job_type: 'walk_forward', kit_id: 'walk_forward:v1.0.0', source_revision: SOURCE_REVISION, source_tree_sha256: SOURCE_TREE_SHA256, snapshot_sha256: SNAPSHOT_SHA256, handler_sha256: '918d147bdf24290e62658ad9c15d6ecfc06b75b2d0b816cae99ff295f0bcd6bc', contract_sha256: '01f78856d76aea589fd80ff7a93b8bf07d4ea9b563457feeb3021d951c1eae2b', artifact_name: 'walk-forward-result.json', snapshot_id: 'synthetic-demo-v1', classification: 'synthetic', parameters: { train_fraction: 0.6, folds: 3 } },
    { job_type: 'monte_carlo', kit_id: 'monte_carlo:v1.0.0', source_revision: SOURCE_REVISION, source_tree_sha256: SOURCE_TREE_SHA256, snapshot_sha256: SNAPSHOT_SHA256, handler_sha256: 'a6f0885f0d3945dc4debc83b63d9ce8b889788ddd7062093b11257d8a487078c', contract_sha256: '0a7acac451fd45292b39574a8d4bdb5307ec7818a71221a948d30aca131c784c', artifact_name: 'monte-carlo-result.json', snapshot_id: 'synthetic-demo-v1', classification: 'synthetic', parameters: { runs: 200, seed: 42 } },
  ],
};

beforeEach(() => {
  resetVoicePlayback();
  resetSpeechBus();
  vi.restoreAllMocks();
  useStore.setState({ user: { id: 'operator-7' } as never });
  vi.spyOn(aiCoreApi, 'jobCatalog').mockResolvedValue({ data: catalog } as never);
  vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot', 'human', 'neutral'] }, speech: { cloud_tts: false } } } as never);
});

describe('governed AI Core action panel', () => {
  it('generates an attributed explanation and creates a review task', async () => {
    const user = userEvent.setup();
    vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot', 'human', 'neutral'] }, speech: { cloud_tts: false } } } as never);
    vi.spyOn(aiCoreApi, 'explanation').mockResolvedValue({ data: { text: 'The evidence is degraded; calibration is unknown.', provider: 'local', model: 'safe-model' } } as never);
    vi.spyOn(aiCoreApi, 'createReviewTask').mockResolvedValue({ data: { task: { id: 'task-1', title: 'Review AI Core defensive evidence', status: 'open' } } } as never);
    render(<GovernedActionPanel data={data} />);
    await user.click(screen.getByRole('button', { name: /Generate explanation/i }));
    expect(await screen.findByText(/calibration is unknown/i)).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Create review task/i }));
    // Creating a task changes state, so it waits for an explicit "Do it".
    expect(screen.getByRole('alertdialog', { name: /Confirm action/i })).toBeTruthy();
    await user.click(screen.getByRole('button', { name: /Do it/i }));
    expect(await screen.findByText(/Review task created/i)).toBeTruthy();
    expect(screen.getByText(/execute against external targets/i)).toBeTruthy();
  });

  it('exposes opt-in presentation controls without auto-starting speech', async () => {
    vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot', 'human', 'neutral'] }, speech: { cloud_tts: false } } } as never);
    render(<GovernedActionPanel data={data} />);
    expect(screen.getByText(/auto-start off/i)).toBeTruthy();
    expect(screen.getByLabelText(/Speak only when requested/i)).not.toBeChecked();
    expect(screen.getByLabelText(/Speak only when requested/i)).toBeDisabled();
    expect(screen.getByText(/browser speech unavailable/i)).toBeTruthy();
    expect(screen.getByLabelText(/Haptic cue on completed action/i)).not.toBeChecked();
  });


  it('makes Speak once an explicit gesture and owns playback until stopped', async () => {
    const original = Object.getOwnPropertyDescriptor(window, 'speechSynthesis');
    class FakeUtterance {
      rate = 1;
      pitch = 1;
      voice: SpeechSynthesisVoice | null = null;
      onboundary: ((event: SpeechSynthesisEvent) => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(public text: string) {}
    }
    const synth = {
      cancel: vi.fn(),
      getVoices: vi.fn(() => []),
      speak: vi.fn(),
    };
    Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: synth });
    vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);

    try {
      const user = userEvent.setup();
      vi.spyOn(aiCoreApi, 'explanation').mockResolvedValue({ data: { text: 'A bounded market explanation.', provider: 'local', model: 'safe-model' } } as never);
      const { unmount } = render(<GovernedActionPanel data={data} />);
      await user.click(screen.getByRole('button', { name: /Generate explanation/i }));
      await screen.findByText('A bounded market explanation.');
      expect(synth.speak).not.toHaveBeenCalled();

      await user.click(screen.getByRole('button', { name: /Speak once/i }));
      expect(synth.speak).toHaveBeenCalledOnce();
      expect(currentSpeech().utterance).toBe('A bounded market explanation.');
      expect(currentSpeech().speaking).toBe(true);

      await user.click(screen.getByRole('button', { name: /Stop speech/i }));
      expect(synth.cancel).toHaveBeenCalled();
      expect(currentSpeech().speaking).toBe(false);
      unmount();
    } finally {
      resetVoicePlayback();
      resetSpeechBus();
      if (original) Object.defineProperty(window, 'speechSynthesis', original);
      else Reflect.deleteProperty(window, 'speechSynthesis');
      vi.unstubAllGlobals();
    }
  });

  it('runs a read-only action at once, and asks before one that changes state', async () => {
    const user = userEvent.setup();
    vi.spyOn(aiCoreApi, 'presenceCapabilities').mockResolvedValue({ data: { avatar: { forms: ['robot'] }, speech: { cloud_tts: false } } } as never);
    const tool = vi.spyOn(aiCoreApi, 'safeTool').mockResolvedValue({ data: { tool: 'system_ops.service_health', allowed: true, value: {} } } as never);
    const createTask = vi.spyOn(aiCoreApi, 'createReviewTask').mockResolvedValue({ data: { task: { id: 't', title: 'x', status: 'open' } } } as never);
    // The spy is shared with the test above, so start from a clean count.
    tool.mockClear();
    createTask.mockClear();
    render(<GovernedActionPanel data={data} />);
    await user.click(screen.getByRole('button', { name: /Run service-health tool/i }));
    expect(tool).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: /Create review task/i }));
    expect(createTask).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /Cancel/i }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(createTask).not.toHaveBeenCalled();
  });
  it('shows the selected kit identity, exact preset, synthetic warning, and full digests', async () => {
    const user = userEvent.setup();
    render(<GovernedActionPanel data={data} />);
    await screen.findByText(/Runner configured: Yes/);
    await user.selectOptions(screen.getByRole('combobox', { name: 'Job' }), 'backtest');
    expect(screen.getByText('Selected kit: backtest:v1.0.0')).toBeTruthy();
    expect(screen.getByText(`Source revision: ${SOURCE_REVISION}`)).toBeTruthy();
    expect(screen.getByText(/Verified live runner commit:/)).toBeTruthy();
    expect(screen.getByText('{"lookback":3,"fee_rate":0.001}')).toBeTruthy();
    expect(screen.getByText(/Fixture: synthetic-demo-v1 · Classification: synthetic/)).toBeTruthy();
    expect(screen.getByRole('note')).toHaveTextContent(/synthetic-only demo fixture/i);
    expect(screen.getByRole('note')).toHaveTextContent(/not market evidence/i);
    await user.click(screen.getByText('Full kit identity and digests'));
    expect(screen.getByText(RUNNER_COMMIT)).toBeTruthy();
    expect(screen.getByText(ALLOWLIST_SHA256)).toBeTruthy();
    expect(screen.getByText('98ad1dac0906d8ac782ebbf940507714f5a96988e64b79a91269b9a9cc2cfc45')).toBeTruthy();
    expect(screen.getByText('477d46459eb4a3d8c055497f3f2b2eb8e7835e01b8dbf4a0db107f2d8b7061b9')).toBeTruthy();
    expect(screen.getByText(SOURCE_TREE_SHA256)).toBeTruthy();
    expect(screen.getByText(SNAPSHOT_SHA256)).toBeTruthy();
  });

  it.each([
    { label: 'source-tree digest', field: 'source_tree_sha256', value: '0'.repeat(64) },
    { label: 'snapshot digest', field: 'snapshot_sha256', value: '0'.repeat(64) },
    { label: 'missing source-tree digest', field: 'source_tree_sha256', value: undefined },
    { label: 'missing snapshot digest', field: 'snapshot_sha256', value: undefined },
  ])('fails closed when the $label does not match', async ({ field, value }) => {
    const changed = {
      ...catalog,
      execution_kits: catalog.execution_kits.map((kit) => kit.job_type === 'report' ? { ...kit, [field]: value } : kit),
    };
    vi.mocked(aiCoreApi.jobCatalog).mockResolvedValue({ data: changed } as never);
    render(<GovernedActionPanel data={data} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/does not match the approved fixed-kit identity/i);
    await userEvent.setup().type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-1');
    expect(screen.getByRole('button', { name: 'Submit job' })).toBeDisabled();
  });

  it.each([
    { runtime: { configured: false, available: false }, status: /Runner configured: No · Runner available: No/, reason: /runner is not configured/i },
    { runtime: { configured: true, available: false }, status: /Runner configured: Yes · Runner available: No/, reason: /runner is configured but unavailable/i },
  ])('keeps submit disabled when runner state is $runtime', async ({ runtime, status, reason }) => {
    vi.mocked(aiCoreApi.jobCatalog).mockResolvedValue({ data: { ...catalog, runtime, trust_root: { ...catalog.trust_root, runner_commit: runtime.configured ? RUNNER_COMMIT : null } } } as never);
    render(<GovernedActionPanel data={data} />);
    await screen.findByText(status);
    expect(screen.queryByText(/Verified live runner commit/)).toBeNull();
    if (runtime.configured) {
      expect(screen.getByText(/Configured expected runner commit:/)).toBeTruthy();
    } else {
      expect(screen.getByText(/Expected runner commit: Not configured/)).toBeTruthy();
    }
    await userEvent.setup().type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-1');
    expect(screen.getByRole('button', { name: 'Submit job' })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent(reason);
  });

  it('fails closed when the catalog request fails', async () => {
    vi.mocked(aiCoreApi.jobCatalog).mockRejectedValue(new Error('offline'));
    render(<GovernedActionPanel data={data} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/catalog could not be loaded/i);
    await userEvent.setup().type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-1');
    expect(screen.getByRole('button', { name: 'Submit job' })).toBeDisabled();
  });

  it('rejects a mismatched catalog and keeps submission disabled', async () => {
    const changed = { ...catalog, execution_kits: catalog.execution_kits.map((kit) => kit.job_type === 'report' ? { ...kit, handler_sha256: '0'.repeat(64) } : kit) };
    vi.mocked(aiCoreApi.jobCatalog).mockResolvedValue({ data: changed } as never);
    render(<GovernedActionPanel data={data} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/does not match the approved fixed-kit identity/i);
    await userEvent.setup().type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-1');
    expect(screen.getByRole('button', { name: 'Submit job' })).toBeDisabled();
  });

  it.each([
    { label: 'missing', trust_root: { ...catalog.trust_root, allowlist_sha256: undefined } },
    { label: 'mismatched', trust_root: { ...catalog.trust_root, allowlist_sha256: 'a'.repeat(64) } },
  ])('rejects a $label allowlist digest and keeps submission disabled', async ({ trust_root }) => {
    vi.mocked(aiCoreApi.jobCatalog).mockResolvedValue({ data: { ...catalog, trust_root } } as never);
    render(<GovernedActionPanel data={data} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/does not match the approved fixed-kit identity/i);
    await userEvent.setup().type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-1');
    expect(screen.getByRole('button', { name: 'Submit job' })).toBeDisabled();
  });

  it.each([
    { label: 'missing', runner_commit: null },
    { label: 'malformed', runner_commit: '0123456789ABCDEF0123456789abcdef01234567' },
  ])('rejects a $label runner commit when the runner claims availability', async ({ runner_commit }) => {
    vi.mocked(aiCoreApi.jobCatalog).mockResolvedValue({ data: { ...catalog, trust_root: { ...catalog.trust_root, runner_commit } } } as never);
    render(<GovernedActionPanel data={data} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/does not match the approved fixed-kit identity/i);
    await userEvent.setup().type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-1');
    expect(screen.getByRole('button', { name: 'Submit job' })).toBeDisabled();
  });

  it.each(['test_suite', 'docs_check'] as const)('identifies %s as a legacy non-kit job', async (legacyType) => {
      const submit = vi.spyOn(aiCoreApi, 'submitJob').mockResolvedValue({ data: { job_id: 'j1', job_type: legacyType, status: 'queued' } } as never);
      const user = userEvent.setup();
      render(<GovernedActionPanel data={data} />);
      await screen.findByText(/Runner configured: Yes/);
      await user.selectOptions(screen.getByRole('combobox', { name: 'Job' }), legacyType);
      expect(screen.getByText(legacyType)).toBeTruthy();
      expect(screen.getByText(/is a legacy non-kit job/)).toBeTruthy();
      expect(screen.queryByRole('region', { name: 'Selected execution kit' })).toBeNull();
      expect(screen.queryByRole('note')).toBeNull();
      await user.type(screen.getByLabelText('Operator-scoped reference'), 'opaque-ref-legacy');
      await user.click(screen.getByRole('button', { name: 'Submit job' }));
      // `job` is an `execute`-tier action: the panel asks first and the
      // server checks again on every call, so submitting is two clicks.
      await user.click(screen.getByRole('button', { name: 'Do it' }));
      expect(submit).toHaveBeenCalledWith({ job_type: legacyType, approval_ref: 'opaque-ref-legacy', requested_by: 'operator-7' });
  });

  it('sends only the job type, opaque operator-scoped reference, and current operator', async () => {
    const user = userEvent.setup();
    const submit = vi.spyOn(aiCoreApi, 'submitJob').mockResolvedValue({ data: { job_id: 'j1', job_type: 'report', status: 'queued' } } as never);
    render(<GovernedActionPanel data={data} />);
    await screen.findByText(/Runner configured: Yes/);
    await user.type(screen.getByLabelText('Operator-scoped reference'), 'ref-7');
    await user.click(screen.getByRole('button', { name: 'Submit job' }));
    // `job` is an `execute`-tier action: the panel asks first and the
    // server checks again on every call, so submitting is two clicks.
    await user.click(screen.getByRole('button', { name: 'Do it' }));
    expect(submit).toHaveBeenCalledWith({ job_type: 'report', approval_ref: 'ref-7', requested_by: 'operator-7' });
  });
});
