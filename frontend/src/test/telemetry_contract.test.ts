import { describe, expect, it } from 'vitest';
import { formatTelemetryMetric, normaliseMetricsPayload } from '../lib/telemetry';

describe('observability telemetry contract', () => {
  it('scrubs legacy zero sentinels when the source says unavailable', () => {
    const metrics = normaliseMetricsPayload({
      availability: 'unavailable',
      measurement_status: 'unmeasured',
      request_rate: 0,
      error_rate: 0,
      unavailable_reason: 'sink_outage',
    });

    expect(metrics?.request_rate).toBeNull();
    expect(metrics?.error_rate).toBeNull();
    expect(formatTelemetryMetric(metrics, 'request_rate')).toBe('— not measured');
  });

  it('keeps a measured zero and supports a legacy payload with no status fields', () => {
    const metrics = normaliseMetricsPayload({ request_rate: 0, error_rate: 0 });

    expect(metrics?.availability).toBe('measured');
    expect(metrics?.measurement_status).toBe('partial');
    expect(formatTelemetryMetric(metrics, 'request_rate', (value) => value.toFixed(1))).toBe('0.0');
    expect(formatTelemetryMetric(metrics, 'memory_percent')).toBe('—');
  });

  it('accepts the legacy metrics envelope without changing its numeric fields', () => {
    const metrics = normaliseMetricsPayload({ metrics: { cpu_percent: 12.5 } });

    expect(metrics?.cpu_percent).toBe(12.5);
    expect(metrics?.availability).toBe('measured');
  });
});
