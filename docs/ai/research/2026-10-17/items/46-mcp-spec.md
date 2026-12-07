# 46 — Model Context Protocol (MCP) specification

**Inspection date:** 2026-10-17\
**Primary reference:** [modelcontextprotocol/specification](https://github.com/modelcontextprotocol/specification)

## Relevance to HOPEFX AI Hub

MCP is relevant as an integration protocol for connecting an AI application to external context and capabilities. It standardizes communication between a host application, its MCP clients/connectors, and MCP servers. Servers may expose **resources** (data/context), **prompts** (templated workflows), and **tools** (functions the model may invoke); protocol utilities include capability negotiation, progress, cancellation, errors, logging, and authorization/security concerns. The official introduction gives examples such as calendar/Notion access, database-connected enterprise assistants, and controlling Blender to create 3D designs. This is a connectivity and execution interface, not an AI model, visual component, trading strategy, or content-generation renderer. [1] [2]

For an AI hub, the adaptable value is a common adapter boundary for approved data sources and actions, rather than bespoke coupling for every provider. The interface can make capabilities discoverable and composable, but does not itself deliver trustworthy providers, safe permissions, finance-domain semantics, or an end-user UX.

## Interaction pattern and rendering classification

The documented interaction pattern is a stateful client/server protocol using JSON-RPC messages and capability negotiation. The host initiates connections through MCP clients; servers provide capabilities. Tools can be invoked by the AI application, while resources and prompts provide context or templated interaction. The protocol also specifies server-originated capabilities such as sampling, roots, and elicitation. Official security guidance warns that tools can represent arbitrary code execution and calls for explicit user consent, clear authorization UI, privacy controls, and careful handling of tool descriptions. [2]

**Rendering:** none is specified or verified. MCP transports structured messages; it does not define a visual rendering engine, scene format, animation runtime, or model-generation method. The documentation's examples of creating a web app or 3D design describe what a connected AI application can enable, not an MCP rendering implementation. [2] [3]

- **Static image:** not a static-image format or renderer.
- **Articulated 2D/2.5D:** not a 2D scene, rigging, or animation system.
- **Rigged 3D:** not a 3D renderer or rigging format. It may expose tools to an external 3D application; that application's rendering/execution is separate from MCP.
- **Generation/editing/execution distinction:** MCP standardizes requests/responses and tool access. Generation or editing is performed by the model or a connected application/tool; execution occurs at the server/tool side; rendering belongs to a downstream visual application. No runnable visual demo was inspected for this assessment.

## Evidence level

**Docs/source; no runtime verification.** The GitHub repository landing page identifies the specification, protocol schema, and official documentation, and says schemas are authored in TypeScript with JSON Schema also available. The official specification and introduction were read directly. GitHub's schema directory is visible and organized by specification versions, but its source files were not individually opened or executed. No MCP client/server was run and no working visual demo was verified. [1] [2] [3] [4]

## Recommendation: ADAPT

**Adapt the protocol as an optional integration architecture** if the Hub needs to connect multiple external AI/data/action services. Define trusted servers and least-privilege capabilities, review actions with clear user approval, and gate sensitive operations behind authorization and audit controls. Do not adopt MCP as an image/animation rendering solution or assume that protocol compatibility guarantees useful, secure, or financially correct tools. For trading workflows, validate returned data provenance, freshness, schemas, and action bounds independently. Reject unreviewed arbitrary tool execution and do not imply that a connected tool's output is endorsed by MCP.

## Licence and attribution

The root `LICENSE` says the project is undergoing a transition: new code and specification contributions are under **Apache-2.0**; documentation contributions excluding specifications are under **CC-BY-4.0**; contributions still under original MIT terms without relicensing consent remain MIT, and rights beyond their applicable original license are not conveyed. Thus the exact applicable license is contribution-specific; do not treat the whole repository as uniformly Apache-2.0. The repository README's statement that the project is MIT-licensed is inconsistent with the more detailed current root LICENSE, and GitHub API metadata reports `NOASSERTION`. Check the specific material and its notices before copying or redistributing it. For reuse of specification text, follow the applicable specification contribution license (new spec contributions Apache-2.0, legacy contributions potentially MIT). For ordinary non-spec documentation, CC-BY-4.0 attribution applies. Apache redistribution requires, among other conditions, a copy of the license, notices of modified files, and retention of relevant copyright/patent/trademark/attribution notices; CC-BY requires attribution under its terms. The inspected sources do not establish a single copyright-holder string for every contribution. [1] [4] [5]

**Suggested factual attribution:** “Model Context Protocol specification, modelcontextprotocol, https://github.com/modelcontextprotocol/specification” with a link to the relevant license and any applicable notices. This is an attribution suggestion, not a claim that attribution alone satisfies every license condition.

## Mobile, accessibility, performance

The specification does not prescribe a mobile UI, visual accessibility standard, layout, or rendering performance target. Those remain host/application responsibilities. A mobile host should design usable consent and tool-review flows, convey the consequences of actions, and support accessible controls and status/error feedback. Protocol calls, server availability, payload sizes, context volume, latency, and tool execution time can affect perceived performance, but no benchmark or mobile implementation was verified here. Network access and long-running tools should be treated as potential latency/failure points; cancellation and progress are documented utilities, not guarantees of a particular UX. [2]

## Integration cost and limitations

Integration cost is **moderate to high and implementation-dependent**: implement or select a compatible MCP host/client, connect to server transports, negotiate capabilities, map resources/prompts/tools into Hub UX, manage authentication and lifecycle, and build consent, authorization, logging, error, timeout/cancellation, and data-provenance controls. The protocol can reduce one-off connector coupling, but MCP support alone does not ensure every server has equivalent semantics, quality, security, uptime, or compatibility. Server deployment, credentials, network policy, schema/version changes, and tool-specific validation remain operational responsibilities. The exact transport versions and implementation details should be checked against the chosen specification revision and SDK; no integration was implemented or load-tested for this note. [2] [3]

## References

[1]: https://github.com/modelcontextprotocol/specification "MCP specification repository"
[2]: https://modelcontextprotocol.io/specification/2025-11-25 "MCP specification overview and security"
[3]: https://modelcontextprotocol.io/introduction "MCP official introduction"
[4]: https://github.com/modelcontextprotocol/specification/tree/main/schema "MCP schema directory"
[5]: https://raw.githubusercontent.com/modelcontextprotocol/specification/main/LICENSE "MCP repository license terms"
