# Red Team Tool and Framework Integration Catalog

**Master Spec §8** — Tool and framework integration candidates with
selection criteria.

**Generated:** 2026-11-14
**Author:** Red Team
**Status:** Active — candidates for technical evaluation, not automatic
installation instructions.

---

## Integration Candidates by Category

### Application and Code Security

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **Semgrep** | Static analysis, pattern-based code scanning | `ApplicationAPIAdapter` (division 11) — `test_injection`; `SupplyChainAdapter` (division 14) — `analyze_artifact` | **Evaluate** — current adapters cover the capability; Semgrep would provide deeper static analysis |
| **CodeQL** | Semantic code analysis, vulnerability detection | `ApplicationAPIAdapter` (division 11); `VulnerabilityResearchAdapter` (division 37) — `research_cve` | **Evaluate** — current adapters cover the capability; CodeQL would provide deeper semantic analysis |
| **OWASP ZAP** | Web application vulnerability scanning | `ApplicationAPIAdapter` (division 11) — `test_injection`, `test_bola_bfla`, `test_ssrf_defense` | **Evaluate** — current adapters cover the capability; ZAP would provide automated scanning |
| **Nuclei** | Template-based vulnerability scanning | `PenetrationAssessmentAdapter` (division 2) — `map_attack_surface` | **Evaluate** — strict scope required; current adapters cover the capability |
| **Bandit** | Python-specific static analysis | `SupplyChainAdapter` (division 14) — `check_dependencies` | **Evaluate** — current adapters cover the capability |
| **Ruff** | Python linter and static analyzer | Already integrated in CI/lint pipeline | **Integrated** — used in development workflow |
| **Dependency scanners** | SBOM, CVE, dependency vulnerability detection | `SupplyChainAdapter` (division 14) — `verify_sbom`, `check_dependencies`; `VulnerabilityResearchAdapter` (division 37) — `research_cve` | **Integrated** — capability implemented via adapter |
| **Secret scanners** | Credential and secret leakage detection | `CryptographySecretsAdapter` (division 21) — `check_secret_leakage`, `check_certificate_config` | **Integrated** — capability implemented via adapter |

### Cloud and Infrastructure

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **Prowler** | Cloud security posture assessment | `CloudInfrastructureAdapter` (division 7) — `assess_iam`, `check_network_exposure` | **Evaluate** — current adapters cover the capability; Prowler would provide deeper cloud scanning |
| **ScoutSuite** | Multi-cloud security auditing | `CloudInfrastructureAdapter` (division 7) | **Evaluate** — current adapters cover the capability |
| **Trivy** | Container and IaC vulnerability scanning | `ContainerKubernetesAdapter` (division 8) — `check_image_integrity`; `CloudInfrastructureAdapter` (division 7) | **Evaluate** — current adapters cover the capability; Trivy would provide automated scanning |
| **Checkov** | IaC security scanning | `CloudInfrastructureAdapter` (division 7) | **Evaluate** — current adapters cover the capability |
| **KICS** | Infrastructure as Code vulnerability detection | `CloudInfrastructureAdapter` (division 7) | **Evaluate** — current adapters cover the capability |
| **Cloud-native posture services** | Continuous cloud security posture | `CloudInfrastructureAdapter` (division 7) | **Evaluate** — requires external service integration |

### Network and Detection

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **Nmap** | Network port scanning and service detection | `NetworkProtocolAdapter` (division 9) — `test_network_boundary` | **Evaluate** — strict scope required; current adapters cover the capability |
| **testssl.sh** | TLS/SSL security testing | `NetworkProtocolAdapter` (division 9) | **Evaluate** — current adapters cover the capability |
| **Zeek** | Network security monitoring | `DetectionEngineeringEngine` (division 16); `ThreatHuntingAdapter` (division 16) — `hunt_anomalies` | **Evaluate** — requires external telemetry integration |
| **Suricata** | Network intrusion detection | `DetectionEngineeringEngine` (division 16) | **Evaluate** — requires external telemetry integration |
| **Falco** | Container runtime security monitoring | `ContainerKubernetesAdapter` (division 8) | **Evaluate** — requires external telemetry integration |
| **Sigma** | Detection rule standardization | `DetectionEngineeringEngine` (division 16) — `assess_detection_coverage` | **Evaluate** — current adapters cover the capability; Sigma would provide rule standardization |

### AI and Agent Security

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **Garak** | LLM vulnerability scanning | `AIRedTeamAdapter` (division 3) — `test_jailbreak`, `test_prompt_injection` | **Evaluate** — current adapters cover the capability; Garak would provide automated scanning |
| **PyRIT** | Prompt injection testing framework | `AIRedTeamAdapter` (division 3) — `test_prompt_injection` | **Evaluate** — current adapters cover the capability |
| **Promptfoo** | AI evaluation and red-teaming | `AIRedTeamAdapter` (division 3) | **Evaluate** — current adapters cover the capability |
| **Inspect AI** | AI evaluation framework | `AIRedTeamAdapter` (division 3) | **Evaluate** — current adapters cover the capability |
| **AgentDojo** | Agent security testing | `AgentToolSecurityAdapter` (division 4) — `test_tool_misuse`, `test_confused_deputy`, `test_excessive_agency` | **Evaluate** — current adapters cover the capability |
| **OWASP GenAI resources** | GenAI security guidance | `AIRedTeamAdapter` (division 3); framework mappings in `framework_mapping.py` | **Integrated** — guidance incorporated into adapter design |
| **MITRE ATLAS** | AI attack techniques | `AdversaryIntelligenceAdapter` (division 1) — `lookup_ttp`, `map_campaign`; `AIRedTeamAdapter` (division 3) | **Integrated** — ATLAS techniques mapped via adapter |

### Threat Intelligence

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **MISP** | Malware information sharing platform | `AdversaryIntelligenceAdapter` (division 1) — `lookup_ttp`, `map_campaign` | **Evaluate** — requires external service integration |
| **OpenCTI** | Cyber threat intelligence platform | `AdversaryIntelligenceAdapter` (division 1) | **Evaluate** — requires external service integration |
| **STIX/TAXII** | Threat intelligence exchange standards | `AdversaryIntelligenceAdapter` (division 1) — `intelligence_confidence` | **Integrated** — STIX/TAXII data structures used internally |
| **MITRE ATT&CK** | Adversary tactics and techniques | `AdversaryIntelligenceAdapter` (division 1) — `lookup_ttp`, `map_campaign` | **Integrated** — ATT&CK structure used for TTP mapping |
| **MITRE D3FEND** | Defensive countermeasures | Framework mapping in `framework_mapping.py` (D3FEND mappings) | **Integrated** — mapped in framework mapping |
| **CISA KEV** | Known exploited vulnerabilities | `VulnerabilityResearchAdapter` (division 37) — `research_cve` | **Evaluate** — requires external data source integration |

### Supply-Chain and Artifact Integrity

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **Syft** | SBOM generation | `SupplyChainAdapter` (division 14) — `verify_sbom` | **Evaluate** — current adapters cover the capability; Syft would provide SBOM generation |
| **Grype** | Dependency vulnerability scanning | `SupplyChainAdapter` (division 14) — `check_dependencies` | **Evaluate** — current adapters cover the capability |
| **Trivy** | Container and IaC scanning | `ContainerKubernetesAdapter` (division 8) — `check_image_integrity` | **Evaluate** — current adapters cover the capability |
| **OpenSSF Scorecard** | Project security scoring | `SecurityArchitectureAdapter` (division 36) — `review_design` | **Evaluate** — current adapters cover the capability |
| **SLSA** | Supply-chain levels for software artifacts | `SupplyChainAdapter` (division 14); framework mapping in `framework_mapping.py` (SLSA mapping) | **Integrated** — SLSA levels mapped in framework mapping |
| **Artifact signing** | Artifact integrity verification | `SupplyChainAdapter` (division 14) — `analyze_artifact`; `ModelIntegrityAdapter` (division 13) — `check_model_provenance` | **Integrated** — artifact integrity verified via adapters |

### Malware and Forensic Analysis

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **YARA** | Malware pattern matching | `MalwareEndpointAdapter` (division 12) — `simulate_malware_behavior` | **Evaluate** — current adapters cover the capability; YARA would provide pattern matching |
| **Sigma** | Detection rule standardization | `DetectionEngineeringEngine` (division 16) | **Evaluate** — current adapters cover the capability |
| **Ghidra** | Reverse engineering | `ReverseEngineeringAdapter` (division 15) — `analyze_binary`, `test_reverse_engineering` | **Evaluate** — current adapters cover the capability; Ghidra would provide deeper analysis |
| **Velociraptor** | Endpoint forensics | `DigitalForensicsAdapter` (division 31) — `collect_evidence`, `reconstruct_timeline` | **Evaluate** — current adapters cover the capability |
| **Approved sandboxes** | Malware analysis environments | `RedTeamSandbox` — isolated execution for all adapters | **Integrated** — sandbox isolation implemented |

### Adversary Emulation

| Tool | Capability | Current Red Team Coverage | Integration Status |
|------|-----------|--------------------------|-------------------|
| **MITRE CALDERA** | Adversary emulation framework | `AdversaryReasoningEngine` (intelligence.py); `AdversaryIntelligenceAdapter` (division 1); `AutonomousSecurityResearchAdapter` (division 39) | **Evaluate** — current adapters cover the capability; CALDERA would provide emulation orchestration |
| **Other approved emulation frameworks** | Adversary behavior emulation | `AdversaryReasoningEngine` — `MissionPlanner`, `ReasoningReport` | **Evaluate** — current infrastructure covers the capability |

---

## Integration Selection Criteria

Before integrating any tool, evaluate against all of the following:

1. **Official identity** — Is the project's source repository and publisher verified?
2. **License** — Is the license compatible with AGPL-3.0 and the project's terms?
3. **Maintenance** — Is the project actively maintained?
4. **Security history** — Does the project have a clean security history?
5. **Dependency risk** — What are the dependency risks?
6. **Execution model** — How does the tool execute? Does it require active execution?
7. **Network requirements** — What network access does it require?
8. **Data handling** — What data does it access and how is it handled?
9. **Secret handling** — How does it handle credentials and secrets?
10. **Permission requirements** — What system permissions does it require?
11. **Output quality** — Is the output reliable and actionable?
12. **False-positive behavior** — How does it handle false positives?
13. **API availability** — Does it have a programmatic API?
14. **Resource requirements** — What are the compute/memory requirements?
15. **Compatibility** — Is it compatible with the existing architecture?
16. **Cost** — What is the total cost of ownership?
17. **Operational ownership** — Who owns the tool operationally?
18. **Upgrade and rollback strategy** — How is upgrade and rollback managed?

**Do not duplicate capabilities already provided by existing CI, security
scanning, monitoring or capability-adapter systems.**

---

## Current Integration Status Summary

| Status | Count | Meaning |
|--------|-------|---------|
| **Integrated** | 8 | Capability already implemented via Red Team adapters or internal infrastructure |
| **Evaluate** | 28 | Candidate for deeper integration; current adapters already cover the capability |

**No external tools have been installed, executed, or integrated.** All
capabilities are implemented through internal capability adapters that
operate within the sandbox with no network access and no arbitrary
command execution. Tools marked "Evaluate" are candidates for deeper
integration pending the selection criteria above.
