# Gateway performance measurements

The gateway now records comparable timing evidence across configured providers without changing the configured model chain, retry policy, budget controls, or cache behavior. The measurement seam is the common gateway/provider interface, so hosted providers, Ollama, and embedding calls use one schema.

## Metrics and interpretation

- `attempts[].elapsed_ms` measures one dispatched provider attempt, including failures. Skips such as missing credentials or an open circuit are not provider latency samples.
- `timings.provider_call_ms` measures the served provider method from gateway dispatch until its result is returned. It includes transport, provider work, response parsing, and adapter overhead; it is **not** a vendor's pure inference/decode time.
- `latency_ms` remains the gateway call duration, including chain resolution, fallback legs, and output scanning. It is not the same as a single provider's duration.
- `timings.time_to_first_chunk_ms` is measured from dispatch until the first nonempty chunk released by the output guardrail. Adapter chunks are not guaranteed to equal one token, so this is a first-visible-output proxy for TTFT, not a token-level guarantee.
- `timings.output_tokens_per_second` is reported output-token usage divided by the observed time after the first released chunk until settlement. It is an end-user-observed streaming-rate estimate, not a provider-native decode benchmark. It is absent when the provider does not stream or does not report output usage.
- Embeddings have provider-call timing but no first-chunk or generation-rate measurement.
- Cache hits are labeled `execution_path: cache` and are excluded from provider speed profiles; cached historical provider timings are cleared from the current response.

Numeric measures are finite, non-negative values. A metric that was not observed is `null` with an explanatory reason in telemetry, never a fabricated zero. The Super Admin AI Core telemetry route exposes profiles grouped by provider, model, and role, with sample counts and nearest-rank p50/p95 values.

## Retention and privacy

The live profile aggregates only the existing bounded, process-local audit ring (up to 500 recent records total). It resets with the process and is an operational read view, not a replacement for the configured durable audit sink. When the sink is installed, the same allowlisted timing payload is persisted with the call record.

Timing records do not retain prompts, audio, images, or arbitrary provider payloads. The audit keeps the existing prompt digest; the timing object admits only a fixed set of path labels and numeric fields. Access is through the existing Super Admin-only AI Core telemetry boundary.

## Optimization decisions

A blanket promise of millisecond reasoning is not technically supportable for hosted models: network distance, provider queueing, prompt length, model choice, generation length, and fallback behavior all contribute. A fast first chunk can improve perceived responsiveness while full completion still takes seconds. Local inference is also hardware- and model-dependent.

Use the measured per-model distributions alongside representative, privacy-appropriate prompts, correctness/evaluation scores, failure rate, and spend before changing the chain. Consider quantization, model compilation/optimization, batching, or a different local serving runtime only after benchmarking on the actual deployment hardware and validating output quality and safety. Do not silently reorder providers or weaken safety controls merely to make the latency panel look faster.
