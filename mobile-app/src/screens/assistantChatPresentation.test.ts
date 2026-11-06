import { formatFreshnessLabel, normalizeToolEvidence } from './assistantChatPresentation';

describe('assistant evidence presentation', () => {
  it('preserves name-only tool evidence and labels missing freshness explicitly', () => {
    const result = normalizeToolEvidence(['risk_status']);
    expect(result.tools).toEqual([
      {
        name: 'risk status',
        succeeded: null,
        freshness: 'Timestamp not reported',
      },
    ]);
    expect(result.omitted).toBe(0);
  });

  it('discloses how many tool results are omitted from the visible summary', () => {
    const result = normalizeToolEvidence(
      Array.from({ length: 9 }, (_, index) => ({ tool: `tool_${index}`, ok: true, data: {} }))
    );
    expect(result.tools).toHaveLength(8);
    expect(result.omitted).toBe(1);
  });

  it('formats source timestamps in UTC rather than ambiguous device-local time', () => {
    expect(formatFreshnessLabel({ as_of: '2026-10-21T20:01:02Z' })).toBe(
      'As of 2026-10-21 20:01:02 UTC'
    );
  });

  it('does not infer that an unmarked lookup is current', () => {
    expect(formatFreshnessLabel({ value: 12 })).toBe('Timestamp not reported');
    expect(formatFreshnessLabel({ is_stale: true })).toBe('Marked stale by source');
  });

  it('preserves timestamp and stale state from nested market-chart summaries', () => {
    expect(formatFreshnessLabel({ data: { summary: { as_of: '2026-10-21T20:01:02Z', stale: true } } }))
      .toBe('Marked stale by source · 2026-10-21 20:01:02 UTC');
    expect(formatFreshnessLabel({ data: { summary: { as_of: '2026-10-21T20:01:02Z' } } }))
      .toBe('As of 2026-10-21 20:01:02 UTC');
  });

  it('does not call a future-dated source timestamp current', () => {
    const future = new Date(Date.now() + 10 * 60_000).toISOString();
    expect(formatFreshnessLabel({ as_of: future, stale: false })).toMatch(/^Future timestamp · /);
  });
});
