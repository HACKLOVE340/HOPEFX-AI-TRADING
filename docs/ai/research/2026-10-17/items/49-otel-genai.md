# OpenTelemetry GenAI semantic conventions — item 49

**Inspection date:** 2026-10-17\
**Reference:** [OpenTelemetry Semantic Conventions](https://github.com/open-telemetry/semantic-conventions)\
**Current GenAI source:** [OpenTelemetry GenAI Semantic Conventions](https://github.com/open-telemetry/semantic-conventions-genai)

## Relevance to HOPEFX AI Hub

This is a telemetry vocabulary and convention set, not a visual/AI-generation product. It is relevant as a potential observability foundation for instrumenting HOPEFX AI Hub's model inference, agent/tool activity, embeddings, retrieval, evaluation, and MCP interactions. The GenAI-specific material has moved out of the originally cited core repository into the dedicated `semantic-conventions-genai` repository; the former GenAI documentation page explicitly marks itself moved and unmaintained. Shared/general conventions remain in the core repository. [1] [2] [3]

## What it does; interaction and rendering

The project standardizes semantic attribute names and meanings for collecting, producing, and consuming telemetry. The dedicated GenAI project documents conventions covering spans, metrics, and events for GenAI clients, agents, tool execution, evaluation, and MCP, with provider-specific namespaces such as `openai.*`. It is not an interactive UI, image asset, renderer, model-generation service, or execution engine. Its interaction pattern is implementation-facing: instrument application operations to emit OpenTelemetry telemetry using documented names, then send/read that telemetry through an OTel-compatible pipeline/backend. The repository itself provides definitions and reference conformance scenarios, not a hosted runtime demo. [1] [2] [4]

**Rendering classification (verified):** no visual rendering capability. Static image: **not applicable / none evidenced**. Articulated 2D/2.5D: **not applicable / none evidenced**. Rigged 3D: **not applicable / none evidenced**. Do not interpret telemetry conventions as rendering, generation/editing, or execution capabilities. There is no verified visual output or visual rendering method to report.

## Evidence and implementation inspection

**Evidence level: docs + source, with limited runtime/demo evidence.** The main README states that human-readable docs reside in `docs/` and much of the content is generated from YAML definitions in `model/`. The GenAI docs explain that local namespaces are maintained in this split-out repository and cross-references use pinned upstream core conventions. [1] [2]

The actual GenAI attribute reference includes concrete normative guidance. For example, `gen_ai.input.messages` are ordered as sent and may be filtered/truncated; content fields such as input/output messages, system instructions, prompt variables, tool-call arguments/results, and memory can include sensitive or personally identifiable information. Some memory content is recommended not to be captured by default and should require explicit opt-in. Structured message data has schema/representation requirements. This is important for a trading/financial product: do not indiscriminately export prompts, user/customer data, account/trade details, secrets, or tool payloads. Apply explicit redaction, opt-in capture, access controls, retention limits, and exporter/backend review. [5]

The dedicated repository's `reference/` documentation describes runnable Python scenarios that exercise client SDKs against a deterministic local mock server, emit spans/metrics/logs, and validate captured telemetry against conventions using OTel Weaver. It links generated per-library support reports, with coverage across multiple clients and operations. This is source-backed conformance evidence, not proof that every listed implementation works in the target HOPEFX environment or a public live demo. I did not execute the scenarios or verify a deployed demo. [4]

## Recommendation: ADAPT

**Adapt the conventions for backend observability, not as a UI or graphics dependency.** Their shared naming scheme can support comparable traces and metrics across model providers and agent/tool flows. Begin with low-risk operational attributes (operation/provider/model identifiers, status, duration/token usage where appropriate) and map instrumentation to the current GenAI conventions. Treat content-capture attributes as sensitive and disabled unless a reviewed, narrow diagnostic use case explicitly enables them. Confirm convention stability/version and each instrumentation library's actual support before depending on attribute-level behavior. Reject any interpretation of this repository as a way to generate or render visuals; it supplies no such capability. [2] [4] [5]

## Licence and attribution

Both inspected repositories publish **Apache License 2.0**. The dedicated GenAI repository's `LICENSE` is the Apache License, Version 2.0 (January 2004). Its redistribution terms require giving recipients a copy of the license, marking modified files with prominent change notices, retaining applicable copyright/patent/trademark/attribution notices in source distributions, and carrying applicable `NOTICE` attributions where a NOTICE file is included. The license grants broad copyright and qualifying patent permissions, includes warranty/liability disclaimers, and does not grant a general trademark license. The fetched license text does not show a named copyright owner in a top-level copyright line; therefore use the exact attribution **“OpenTelemetry GenAI Semantic Conventions — Apache License 2.0”**, retain upstream notices/license and any applicable NOTICE file, and do not invent a year or rights-holder name. [6] [7]

## Mobile, accessibility, performance

No mobile client, visual interface, or accessibility implementation was evidenced; these dimensions are **not applicable to the convention repository itself**. If HOPEFX surfaces telemetry in a mobile-facing dashboard, mobile responsiveness, keyboard/screen-reader semantics, contrast, chart alternatives, and reduced-motion behavior belong to that dashboard implementation and are not guaranteed by these conventions. Performance is also implementation-dependent: instrumentation/export volume, batching, sampling, serialization, and backend costs are not benchmarked by the conventions. Recording large structured message/payload attributes can materially increase telemetry volume and expose sensitive content; avoid such capture by default and size sampling/retention/export policies to measured needs. [2] [4] [5]

## Integration cost and limitations

Expected cost is **moderate, conditional on existing OpenTelemetry instrumentation**: adopt compatible SDK/instrumentation versions, add or configure GenAI spans/metrics/events, ensure exporter and backend preserve the relevant attributes, and validate emitted telemetry against the selected convention version. Cost rises when adding custom instrumentation, adapting provider-specific semantics, implementing redaction/consent controls, or changing a backend/schema pipeline. Reference scenario support is uneven by library/signal, and convention conformance is not the same as end-to-end product integration or correctness. The docs and generated YAML evolve; pin versions and test upgrades. The page at the original core URL is a move notice, so use the dedicated GenAI repo for current GenAI-specific definitions. [2] [3] [4]

## References

[1]: https://github.com/open-telemetry/semantic-conventions "OpenTelemetry Semantic Conventions repository"
[2]: https://github.com/open-telemetry/semantic-conventions-genai "OpenTelemetry GenAI Semantic Conventions repository"
[3]: https://opentelemetry.io/docs/specs/semconv/gen-ai/ "Moved GenAI semantic conventions page"
[4]: https://github.com/open-telemetry/semantic-conventions-genai/tree/main/reference "GenAI reference scenarios and support reports"
[5]: https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/registry/attributes/gen-ai.md "GenAI attribute registry"
[6]: https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/LICENSE "GenAI repository Apache License 2.0"
[7]: https://raw.githubusercontent.com/open-telemetry/semantic-conventions/main/LICENSE "Core repository Apache License 2.0"
