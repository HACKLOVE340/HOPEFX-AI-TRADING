export interface ToolEvidence {
  name: string;
  succeeded: boolean | null;
  freshness: string;
}

export interface NormalizedToolEvidence {
  tools: ToolEvidence[];
  omitted: number;
}

const MAX_VISIBLE_TOOL_RESULTS = 8;
const MAX_TOOL_NAME_CHARS = 80;
const FUTURE_TIMESTAMP_TOLERANCE_MS = 60_000;

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function displayName(value: string): string {
  return value.trim()
    .replace(/^assistant\./, '')
    .replace(/[_-]+/g, ' ')
    .slice(0, MAX_TOOL_NAME_CHARS);
}

export function formatFreshnessLabel(data: unknown): string {
  const record = asRecord(data);
  const nested = asRecord(record?.data);
  const summary = asRecord(nested?.summary) ?? asRecord(record?.summary);
  const sources = [record, nested, summary].filter((value): value is Record<string, unknown> => value !== null);

  for (const source of sources) {
    const stale = source.is_stale === true || source.stale === true;
    const current = source.is_stale === false || source.stale === false;
    for (const key of ['as_of', 'last_bar_at', 'timestamp', 'observed_at', 'updated_at', 'fetched_at']) {
      const raw = source[key];
      if (typeof raw !== 'string' && typeof raw !== 'number') continue;
      const parsed = typeof raw === 'number'
        ? new Date(raw < 1_000_000_000_000 ? raw * 1000 : raw)
        : new Date(raw);
      if (Number.isNaN(parsed.getTime())) continue;
      const timestamp = parsed.toISOString().replace('T', ' ').replace(/\.000Z$/, ' UTC').replace(/Z$/, ' UTC');
      if (parsed.getTime() > Date.now() + FUTURE_TIMESTAMP_TOLERANCE_MS) {
        return `Future timestamp · ${timestamp}`;
      }
      if (stale) return `Marked stale by source · ${timestamp}`;
      if (current) return `Source reports current · ${timestamp}`;
      return `As of ${timestamp}`;
    }
    if (stale) return 'Marked stale by source';
    if (current) return 'Source reports current';
  }
  return 'Timestamp not reported';
}

export function normalizeToolEvidence(value: unknown): NormalizedToolEvidence {
  if (!Array.isArray(value)) return { tools: [], omitted: 0 };
  const normalized: ToolEvidence[] = [];
  for (const entry of value) {
    if (typeof entry === 'string' && entry.trim()) {
      normalized.push({
        name: displayName(entry),
        succeeded: null,
        freshness: 'Timestamp not reported',
      });
      continue;
    }
    const record = asRecord(entry);
    if (!record || typeof record.tool !== 'string' || !record.tool.trim()) continue;
    normalized.push({
      name: displayName(record.tool),
      succeeded: record.ok === true ? true : record.ok === false ? false : null,
      freshness: formatFreshnessLabel(record.data),
    });
  }
  return {
    tools: normalized.slice(0, MAX_VISIBLE_TOOL_RESULTS),
    omitted: Math.max(0, value.length - Math.min(normalized.length, MAX_VISIBLE_TOOL_RESULTS)),
  };
}
