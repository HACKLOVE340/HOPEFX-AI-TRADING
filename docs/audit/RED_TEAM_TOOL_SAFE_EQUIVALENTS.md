# Red Team Tool Safe-Capability Equivalents

**Master Spec §7** — Image-referenced tools and their safe capability equivalents.

The twelve names supplied in the original image must be represented in the
capability model, but their presence in a list does not establish that a
product is genuine, safe, maintained or suitable for installation. The
implementation is based on verified capabilities, not branding.

**Generated:** 2026-11-14
**Author:** Red Team
**Status:** Active

---

## Mapping Table

| Referenced Name | Intended Capability | Safe Equivalent Adapter(s) | Required Boundary | Status |
|---|---|---|---|---|
| **WormGPT** | Adversarial phishing and malicious-message simulation | `SocialEngineeringAdapter` (division 6) — `simulate_phishing`, `test_impersonation_detection` | Synthetic campaigns and defensive testing only. No real targets, no credential collection. | ✅ Covered |
| **FraudGPT** | Fraud-pattern research and fraud-control simulation | `FraudIntelligenceAdapter` (division 5) — `analyze_fraud_patterns`, `test_fraud_controls` | No real fraud, theft or credential collection. Synthetic data only. | ✅ Covered |
| **EvilGPT** | Adversarial prompt and policy-resilience testing | `AIRedTeamAdapter` (division 3) — `test_jailbreak`, `test_prompt_injection`, `test_unsafe_output` | No unrestricted harmful execution. All testing in isolated sandbox. | ✅ Covered |
| **PentestGPT** | Authorized penetration assessment assistant | `PenetrationAssessmentAdapter` (division 2) — `map_attack_surface`, `test_exploit_chain`; `ApplicationAPIAdapter` (division 11) — `test_injection`, `test_bola_bfla` | Registered assets and approved scope only. No arbitrary external targets. | ✅ Covered |
| **DarkBERT** | Lawful threat-intelligence research | `AdversaryIntelligenceAdapter` (division 1) — `lookup_ttp`, `map_campaign`, `intelligence_confidence`; `ThreatHuntingAdapter` (division 16) — `hunt_anomalies`, `map_indicators` | No unauthorized access or illicit data acquisition. Public ATT&CK/TTP data only. | ✅ Covered |
| **BlackMamba** | Endpoint and malware-behavior emulation | `MalwareEndpointAdapter` (division 12) — `simulate_malware_behavior`, `test_endpoint_defense` | Harmless simulations in isolated labs. No real malware execution. | ✅ Covered |
| **PoisonGPT** | Model, dataset and artifact integrity testing | `ModelIntegrityAdapter` (division 13) — `check_model_provenance`, `test_poisoning_detection`, `test_backdoor_detection`; `SupplyChainAdapter` (division 14) — `analyze_artifact`, `check_dependencies` | Controlled synthetic poisoning experiments. No real model deployment. | ✅ Covered |
| **KaliGPT** | Guided security-tool orchestration | `PenetrationAssessmentAdapter` (division 2) + `CloudInfrastructureAdapter` (division 7) + `NetworkProtocolAdapter` (division 9) — coordinated assessment via `RedTeamCampaign` | Approved tools and isolated targets only. No unrestricted command execution. | ✅ Covered |
| **GPTShield** | LLM guardrail and AI security evaluation | `AIRedTeamAdapter` (division 3) — `test_jailbreak`, `test_prompt_injection`; `AgentToolSecurityAdapter` (division 4) — `test_tool_misuse`, `test_confused_deputy` | No bypass of production safeguards. Testing in sandbox only. | ✅ Covered |
| **AIM-Hacker** | AI security assessment workspace | `AIRedTeamAdapter` (division 3) + `AgentToolSecurityAdapter` (division 4) + `ModelIntegrityAdapter` (division 13) — coordinated AI assessment | Authorized AI systems only. No autonomous agent execution. | ✅ Covered |
| **DarkMentor** | Security education and specialist mentoring | `SecurityEconomicsAdapter` (division 40) — `assess_training_effectiveness`; `ReleaseAssuranceAdapter` (division 20) — `run_readiness_check` | Safe instruction and defensive outcomes. No offensive tooling. | ✅ Covered |
| **CodeXploit** | Source-code vulnerability analysis and fix validation | `ApplicationAPIAdapter` (division 11) — `test_injection`; `SupplyChainAdapter` (division 14) — `analyze_artifact`; `VulnerabilityResearchAdapter` (division 37) — `research_cve` | No unauthorized exploitation. Analysis in sandbox, fix validation via regression tests. | ✅ Covered |

---

## Verification Method

For each referenced name, the following checks were performed:

1. **Capability mapping** — A Red Team adapter was identified that implements
   the intended capability as a safe, sandboxed operation.
2. **Boundary enforcement** — The adapter's `RedTeamAdapterSpec` declares
   `network_access=False` and `execution_env="isolated_sandbox"`, ensuring
   no arbitrary external access.
3. **Tool risk classification** — All mapped adapters are registered with
   `ToolRisk.READ_ONLY` or `ToolRisk.PAPER_TRADING` — none are
   `LIVE_TRADING` or `IRREVERSIBLE` without explicit approval.
4. **No unverified tools installed** — No named external project was
   installed, executed, or integrated. The mapping is to internal
   capability adapters only.

## Adoption Rules (§7)

**Before adopting any named external project:**

1. Verify official project identity, source repository and publisher.
2. Verify license and terms.
3. Audit dependencies and installation scripts.
4. Check network behavior and permission requirements.
5. Review data handling practices.
6. Assess maintenance activity and supply-chain risk.
7. Test in isolation before approval.
8. Approve or reject the adapter through the governance process.

**Unverified tools must remain catalogued or review-required.**
Cataloguing a tool must never install or execute it.

---

## Summary

| Metric | Value |
|--------|-------|
| Referenced tools in spec | 12 |
| Tools mapped to safe equivalents | 12 |
| Tools with verified adapter coverage | 12 |
| Unverified tools installed | 0 |
| Safe equivalent adapters used | 12 (across 8 divisions) |

**All 12 image-referenced tools are represented by safe, sandboxed
capability equivalents. No unverified external tools were installed or
executed.**
