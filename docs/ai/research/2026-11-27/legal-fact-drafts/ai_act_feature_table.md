# AI features by draft EU AI Act tier (DRAFT, not legal advice)

The tier column is the drafting agent's reading, offered so counsel can correct it, not a classification. The EU
AI Act's text was not read for this draft (UNVERIFIED); the tier names used are the Act's commonly cited four
(prohibited, high-risk, limited/transparency, minimal). Whether the Act applies at all depends on the markets the
owner names (directive 28: "all, unscoped").

| Feature | Code | What it does | Draft tier | Reasoning | Question for counsel |
|---|---|---|---|---|---|
| Trading signals and analysis | `core/signal_engine.py`, `ml/inference_engine.py`, `ai/hub` | model outputs shown to the user; auto-trade only with `ENGINE_AUTOSTART` and `SIGNAL_ENGINE_AUTO_TRADE` (CLAUDE.md); live trading disabled (DIR 17) | minimal (draft) | not among the use areas the drafter understands to be high-risk; no decision about a person | Does a signal shown to a retail trader fall under any listed high-risk area, or under financial-services rules instead? |
| Chat assistant | `ai/assistant/service.py`, `api/chat.py` | answers questions; read-only lookups as the signed-in user (`ai/assistant/caller.py`) | limited / transparency (draft) | users interact with a machine | What disclosure is required that the user is talking to an AI, and where must it appear? |
| Local retrieval fallback | `ai/assistant/retrieval.py` | quotes platform documents verbatim, labelled "Answered by local retrieval, not a language model" | minimal (draft) | extractive, labelled | Is the existing label sufficient disclosure? |
| KYC assistance | `compliance/kyc_provider.py` | identity verification through Sumsub or Onfido | UNVERIFIED (provider-side) | identity checks may involve biometric verification at the provider | Does provider-side biometric verification make HOPEFX a deployer of a high-risk system, and what duties follow? |
| Perception (OCR, detection, gesture, expression) | `ai/perception/providers.py`, `ai/perception/contract.py` | optional providers; facial expression needs explicit consent and refuses identity fields | limited or higher (draft) | expression inference from faces is sensitive; identity fields are refused in code | Is facial-expression inference emotion recognition under the Act, and is it allowed in the chosen markets? |
| Camera evidence (planned, not built) | design only (`docs/ai/research/2026-11-27/camera_evidence_retention_design.md`) | 7-day owner-only clips, consent until revoked (directive 32) | UNVERIFIED | not built | Does storing clips from a camera pointed at the owner's room fall under the Act or only data-protection law? |
| AI-drafted code improvements | `api/admin_jobs.py` (`draft_improvement`, ADR 0022, ADR 0062 item 4) | drafts a patch; a human applies and merges | minimal (draft) | internal tooling, human in the loop | none expected |
| Presence (superadmin only) | `api/ai_presence_signals.py`, `frontend/src/hub/` | shows measured platform state to the superadmin (DIR 22) | minimal (draft) | internal, one user | none expected |

General question for counsel: which obligations fall on HOPEFX as a deployer of hosted general-purpose models
(`ai/gateway/`), given hosted vendors are blocked until a superadmin saves the egress policy (ADR 0064)?
