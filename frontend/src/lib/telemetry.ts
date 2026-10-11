/**
 * Shared observability response contract.
 *
 * Numeric fields remain optional for compatibility with older API payloads. A
 * null value is not a measured zero; it means that the owning source did not
 * provide a reading.
 */
export type TelemetryAvailability = 'measured' | 'unavailable';
export type MeasurementStatus = 'measured' | 'partial' | 'unmeasured';

export interface ObservabilityMetrics {
  cpu_percent?: number | null;
  memory_percent?: number | null;
  request_rate?: number | null;
  error_rate?: number | null;
  latency_p50_ms?: number | null;
  latency_p95_ms?: number | null;
  latency_p99_ms?: number | null;
  active_connections?: number | null;
  period?: string;
  timestamp?: string;
  availability: TelemetryAvailability;
  measurement_status: MeasurementStatus;
  unavailable_reason?: string | null;
}

const METRIC_FIELDS = [
  'cpu_percent',
  'memory_percent',
  'request_rate',
  'error_rate',
  'latency_p50_ms',
  'latency_p95_ms',
  'latency_p99_ms',
  'active_connections',
] as const;

type MetricField = (typeof METRIC_FIELDS)[number];
type UnknownRecord = Record<string, unknown>;

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Normalize direct and legacy `{ metrics: ... }` payloads without inventing readings. */
export function normaliseMetricsPayload(payload: unknown): ObservabilityMetrics | null {
  if (!isRecord(payload)) return null;
  const source = isRecord(payload.metrics) ? payload.metrics : payload;
  const present = METRIC_FIELDS.filter((field) => source[field] !== null && source[field] !== undefined);
  const explicitAvailability = source.availability;
  const availability: TelemetryAvailability =
    explicitAvailability === 'unavailable' || explicitAvailability === 'measured'
      ? explicitAvailability
      : present.length > 0
        ? 'measured'
        : 'unavailable';
  const explicitStatus = source.measurement_status;
  let measurementStatus: MeasurementStatus =
    explicitStatus === 'measured' || explicitStatus === 'partial' || explicitStatus === 'unmeasured'
      ? explicitStatus
      : present.length === METRIC_FIELDS.length
        ? 'measured'
        : 'partial';
  if (availability === 'unavailable' && measurementStatus === 'measured') measurementStatus = 'unmeasured';
  if (availability === 'measured' && measurementStatus === 'unmeasured') measurementStatus = 'partial';

  const result: ObservabilityMetrics = {
    ...(source as Partial<ObservabilityMetrics>),
    availability,
    measurement_status: measurementStatus,
    unavailable_reason: typeof source.unavailable_reason === 'string' ? source.unavailable_reason : null,
  };
  if (availability === 'unavailable') {
    for (const field of METRIC_FIELDS) result[field] = null;
  }
  return result;
}

/** Format a tile without displaying unavailable telemetry as a healthy zero. */
export function formatTelemetryMetric(
  metrics: ObservabilityMetrics | null,
  field: MetricField,
  format: (value: number) => string = (value) => String(value),
): string {
  if (!metrics || metrics.measurement_status === 'unmeasured') {
    return '— not measured';
  }
  const value = metrics[field];
  return typeof value === 'number' && Number.isFinite(value) ? format(value) : '—';
}
