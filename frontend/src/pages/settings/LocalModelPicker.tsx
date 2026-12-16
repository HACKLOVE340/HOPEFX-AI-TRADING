/**
 * Pick which local model answers the presence first (owner request 2026-12-16).
 *
 * The choice is `llm_local_model` in the platform config, saved with the rest of
 * the page. The list and the "installed" marks come from
 * GET /superadmin/platform/local-models, which asks the Ollama server what it has.
 * A chosen model the server lacks is tried, fails, and the next one answers; the
 * banner says which. Choosing never installs a model on the server.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { ErrorBanner } from '../../components/ErrorBanner';
import { extractApiError } from '../../lib/utils';
import { Field, Input, Select, StatusBadge, Button } from './ui';

export interface LocalModelReport {
  saved: string;
  source: string;
  first: string | null;
  candidates: { position: number; model: string; installed: boolean | null }[];
  answering: string | null;
  options: { model: string; installed: boolean | null }[];
  server_reachable: boolean;
  installed_known: boolean;
  warnings: string[];
  assistant_model: string;
  default_model: string;
}

const OTHER = '__other__';

const LABELS: Record<string, string> = {
  'hopefx-assistant': 'HOPEFX assistant (fine-tuned Qwen)',
  llama3: 'Llama 3 (default)',
};

function installedText(installed: boolean | null): string {
  if (installed === true) return 'installed';
  if (installed === false) return 'not installed';
  return 'unknown';
}

export const LocalModelPicker: React.FC<{ value: string; onChange: (v: string) => void }> = ({ value, onChange }) => {
  const [report, setReport] = useState<LocalModelReport | null>(null);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await superadminApi.localModels();
      setReport(res.data as LocalModelReport);
      setLoadError('');
    } catch (e) {
      setLoadError(extractApiError(e) || 'Could not read the local models');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const options = report?.options ?? [
    { model: 'hopefx-assistant', installed: null },
    { model: 'llama3', installed: null },
  ];
  const known = options.some((o) => o.model === value);
  const selectValue = !value ? 'llama3' : known ? value : OTHER;

  const selectOptions = [
    ...options.map((o) => ({
      value: o.model,
      label: `${LABELS[o.model] ?? o.model} · ${installedText(o.installed)}`,
    })),
    { value: OTHER, label: 'Other model name…' },
  ];

  return (
    <>
      <Field
        label="Presence model"
        description="The local model that answers first. The next one in the list answers if it is missing or fails."
      >
        <Select
          aria-label="Presence model"
          value={selectValue}
          options={selectOptions}
          onChange={(e) => onChange(e.target.value === OTHER ? (known ? '' : value) : e.target.value)}
        />
      </Field>
      {selectValue === OTHER && (
        <Field label="Model name" description="As Ollama names it, for example qwen2.5:3b">
          <Input aria-label="Other model name" value={value} placeholder="model-name" onChange={(e) => onChange(e.target.value)} />
        </Field>
      )}
      {loadError && <ErrorBanner level="error" message={loadError} />}
      {report && (
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            status={report.answering ? 'ok' : report.server_reachable ? 'warning' : 'error'}
            label={report.answering ? `Answering first now: ${report.answering}` : 'No local model answering'}
          />
          <span className="text-dim">
            Order: {report.candidates.map((c) => `${c.position}. ${c.model}`).join(', ') || 'none'}
          </span>
          <Button variant="secondary" size="sm" loading={loading} onClick={() => void load()}>Check again</Button>
        </div>
      )}
      {report?.warnings.map((w) => <ErrorBanner key={w} level="warning" message={w} />)}
      {report && report.saved !== value && (
        <ErrorBanner level="info" message="Save the configuration, then check again to see the new order." />
      )}
    </>
  );
};

export default LocalModelPicker;
