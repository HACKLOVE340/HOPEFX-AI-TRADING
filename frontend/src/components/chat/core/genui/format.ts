/** Display of a card value. A missing value is "Unavailable", never 0. */
import type { Metric } from './descriptor';

const n = (v: number, digits: number) => v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: digits });

export function formatDuration(seconds: number): string {
  const d = Math.floor(seconds / 86_400);
  const h = Math.floor((seconds % 86_400) / 3_600);
  const m = Math.floor((seconds % 3_600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}

export function formatValue(value: unknown, format: string, unit?: string | null, text?: string | null): string {
  if (format === 'bool') return typeof value === 'boolean' ? (value ? 'Yes' : 'No') : (text ?? 'Unavailable');
  // A money string from the route is shown exactly as it was sent.
  if (format === 'currency' && text) return unit ? `${text} ${unit}` : text;
  if (text && (value === null || value === undefined)) return text;
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return typeof value === 'string' && value ? value : 'Unavailable';
  }
  switch (format) {
    case 'integer': return n(value, 0);
    case 'percent': return `${n(value, 2)}%`;
    case 'currency': return unit ? `${n(value, 2)} ${unit}` : n(value, 2);
    case 'duration_s': return formatDuration(value);
    default: return n(value, 4);
  }
}

export function metricText(m: Metric): string {
  if ((m.value === null || m.value === undefined) && !m.text) return 'Unavailable';
  return formatValue(m.value ?? null, m.format, m.unit, m.text);
}

export function toneColor(tone: string): string {
  return tone === 'gain' ? 'var(--gain)' : tone === 'loss' ? 'var(--loss)' : tone === 'warn' ? 'var(--warn)' : 'var(--text)';
}

export function shortTime(iso: string | null | undefined): string {
  if (!iso) return 'unknown';
  const t = Date.parse(iso);
  return Number.isFinite(t) ? new Date(t).toISOString().replace('T', ' ').slice(0, 16) + ' UTC' : iso;
}
