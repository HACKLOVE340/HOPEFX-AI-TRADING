# HOPEFX / ARENA
# MASTER RED TEAM, ADVERSARIAL INTELLIGENCE & SECURITY ASSURANCE SPECIFICATION

**Document type:** Master product, engineering, security, AI, infrastructure and operational specification
**Status:** Proposed master specification — requires repository reconciliation and owner review
**Scope:** HOPEFX platform, Arena, AI Core, connected services, authorized test environments and their dependencies
**Purpose:** Define the complete intended Red Team capability, its architecture, specialist domains, intelligence functions, integrations, controls, verification requirements and implementation roadmap

**Operating principle:** Preserve what works. Repair what is broken. Complete what is unfinished. Improve what is weak. Build what is missing. Integrate what is disconnected. Verify what matters.

---

## 1. EXECUTIVE PURPOSE

The objective is to establish a professional, continuously improving Red Team capability inside the existing HOPEFX/Arena ecosystem.

This must not become a collection of unrelated security tools, a collection of chatbot personas, or a dashboard that merely displays security information.

It must become an integrated adversarial security and assurance system capable of:

1. Understanding the systems it is authorized to assess.
2. Understanding how those systems, identities, data, services and dependencies connect.
3. Identifying vulnerabilities, weaknesses, misconfigurations and unsafe assumptions.
4. Reasoning about realistic attack paths and their potential consequences.
5. Designing safe, authorized adversarial experiments.
6. Executing approved tests in appropriate environments.
7. Determining whether defensive controls actually detect and stop the simulated activity.
8. Measuring the impact and severity of discovered weaknesses.
9. Producing reproducible evidence.
10. Recommending and, where authorized, implementing remediation.
11. Independently verifying that remediation works.
12. Converting verified findings into regression tests and continuous security improvements.

The Red Team must understand more than conventional cybersecurity. It must assess the entire environment in which HOPEFX and Arena operate:

- Software and application security.
- APIs and integrations.
- Infrastructure and cloud environments.
- Databases and storage.
- Networks and communication protocols.
- Identity, authentication and authorization.
- AI models, agents, memory and tools.
- Data protection and privacy.
- Financial operations and trading infrastructure.
- Brokers, payments and external providers.
- Software supply chains.
- Human workflows and organizational controls.
- Incident response and forensic readiness.
- Business continuity and disaster recovery.
- Physical, hardware, firmware and connected-device exposure where legitimately in scope.
- The security of the Red Team itself.

The goal is not to collect the largest possible number of security tools. The goal is to establish demonstrable security coverage over every relevant asset, trust boundary, business process and material risk.

### 1.1 What success means

The Red Team should eventually be able to answer, with evidence:

- What assets do we have?
- What are we protecting?
- Who and what can access them?
- Which services trust one another?
- Where are the sensitive data and financial boundaries?
- What can an attacker realistically reach?
- What happens if a critical dependency fails?
- Can an agent be manipulated into misusing its tools?
- Can a broker timeout create duplicate orders?
- Can a user bypass a financial or authorization control?
- Can a malicious dependency compromise a release?
- Can a poisoned model or dataset influence a trading decision?
- Will monitoring detect the behavior?
- Will an alert reach the correct operator?
- Can the system contain the incident?
- Can the organization recover?
- Can we prove that the vulnerability was fixed?
- Can we prove that the Red Team did not exceed its authorization?

A feature is not complete because a page, API, adapter, test file or configuration exists. Completion requires demonstrated behavior and evidence.

---

## 2. DOCUMENT STATUS AND EVIDENCE RULES

This specification is a target-state design and work-control document. It is not a declaration that all capabilities are implemented.

Every capability must have an explicit status.

| Status | Meaning |
|---|---|
| Planned | Approved or proposed for future implementation; no implementation evidence yet |
| Not implemented | Repository inspection confirms that the capability is absent |
| Partial | Some components exist, but important behavior or integration is incomplete |
| Implemented, unverified | Code or configuration exists, but execution and acceptance have not been proven |
| Integrated, unverified | Connected to another component, but end-to-end behavior has not been demonstrated |
| Verified | Required tests and behavioral evidence pass in the stated environment |
| Degraded | Exists but is operating with reduced functionality or unmet dependencies |
| Blocked | Cannot proceed because of an identified dependency, approval or safety restriction |
| Rejected | Evaluated and deliberately excluded, with a documented reason |
| Retired | Previously existed but is no longer an approved active capability |

Every finding must also distinguish:

- Direct observation.
- Retrieved external intelligence.
- Verified repository fact.
- Inference.
- Hypothesis.
- Unverified historical report.
- Proposed design.
- Confirmed runtime result.

Historical audit findings must not automatically be treated as current defects or completed fixes. They must be revalidated against the designated repository, branch and commit.

### 2.1 Required evidence for a completed capability

A capability may only be marked verified when the evidence record identifies:

1. Capability ID and acceptance criteria.
2. Repository and component.
3. Branch and commit SHA.
4. Relevant source paths.
5. Dependencies and configuration.
6. Required permissions.
7. Exact test or execution procedure.
8. Test environment.
9. Actual inputs and outputs.
10. Error and failure behavior.
11. Security and isolation results.
12. Integration behavior.
13. Logs, metrics or other supporting artifacts.
14. Independent verification where required.
15. Remaining limitations.
16. Approval record where the action required approval.

A test definition is not evidence that a test ran. A successful unit test is not proof of production behavior. A model response is not proof that an external action occurred.

---

## 3. SYSTEM SCOPE AND TRUST BOUNDARIES

The Red Team must begin with an inventory of the real environment.

It must not assume that the repository, a README, an architecture diagram or a list of configured integrations represents the complete deployed system.

### 3.1 HOPEFX application and trading environment

The assessment scope includes, where present:

- Frontend applications.
- Backend services and APIs.
- Authentication and authorization.
- User and administrative workflows.
- AI Core.
- AI/ML services.
- Strategy engines.
- Signal generation.
- Market data providers.
- Data normalization.
- Feature engineering.
- Model training and inference.
- Risk management.
- Position sizing.
- Order management.
- Execution services.
- Broker adapters.
- Paper trading.
- Live trading controls.
- Financial ledgers.
- Wallets and payments.
- Notifications.
- Reporting and analytics.
- Database and migrations.
- Cache and queues.
- Background workers.
- Monitoring and alerting.
- Deployment and recovery systems.

### 3.2 Arena and AI environment

The assessment scope includes:

- AI Core and its gateway.
- Model and provider routing.
- Guardrails.
- Evaluation systems.
- Response caching.
- ToolBus.
- Capability adapters.
- Agent orchestration.
- Agent identities and permissions.
- Memory and retrieval.
- Knowledge sources.
- Document processing.
- Sandboxes.
- Persistent workspaces.
- AI Presence and its runtime.
- Spatial or 3D components where present.
- Connected applications.
- Plugin and connector integrations.
- Autonomous workflows.
- Human approval mechanisms.
- Agent-to-agent communication.
- External execution boundaries.

The AI Core owner directive remains authoritative: do not create a competing replacement hub or revive a retired AI Hub architecture without explicit approval. Integrate the Red Team into the approved AI Core architecture.

### 3.3 External dependencies

Inventory all relevant external dependencies, including:

- Broker providers.
- Payment providers.
- Market data providers.
- Cloud infrastructure.
- Hosting platforms.
- DNS and domain providers.
- Email and notification providers.
- Identity providers.
- LLM providers.
- Model registries.
- Package registries.
- Source-control services.
- CI/CD providers.
- Monitoring services.
- Storage and backup providers.
- Connected business applications.

The Red Team must record which dependencies are production, staging, development, test-only or historical.

### 3.4 Trust boundaries to map

At minimum, map:

1. User browser to frontend.
2. Frontend to API.
3. API to authentication provider.
4. API to database.
5. API to cache and queues.
6. Worker to database.
7. Worker to external services.
8. AI model to application.
9. Model output to ToolBus.
10. Tool output to model context.
11. Agent to agent.
12. Agent to memory.
13. Agent to external connector.
14. Application to broker.
15. Broker response to OMS.
16. OMS to financial ledger.
17. Payment provider to wallet or account balance.
18. CI/CD to build artifacts.
19. Build artifacts to deployment.
20. Monitoring system to alerting and incident response.
21. Administrator to privileged controls.
22. Red Team to test environment.
23. Test worker to its host and network.
24. Secrets manager to services.
25. Backup system to recovery environment.

Every boundary must identify the direction of trust, authentication mechanism, authorization policy, data classification, logging behavior, failure mode and responsible owner.

---

## 4. THE COMPLETE RED TEAM CAPABILITY MODEL

The Red Team should be organized into specialist divisions, supported by shared intelligence, policy, evidence, execution and verification infrastructure.

The following divisions define the intended coverage. They are capability families, not a requirement to deploy one independent agent, service or dashboard for every item.

### DIVISION 01 — Adversary Intelligence and Threat Research
**Purpose:** Understand current and emerging threats and translate intelligence into relevant defensive action.
**Capabilities:** Threat actor research, campaign analysis, malware and infrastructure intelligence, vulnerability intelligence, exploit trend analysis, threat sector analysis, financial-sector threat intelligence, cloud threat intelligence, AI and agent threat intelligence, supply-chain threat intelligence, credential abuse intelligence, phishing and social-engineering intelligence, attack technique mapping, threat actor capability assessment, threat intelligence correlation, intelligence confidence scoring, intelligence freshness tracking, indicators of compromise management, threat intelligence source provenance, false-positive and stale-indicator management, threat forecasting with uncertainty labels, strategic threat reports, technical threat briefings.
**Acceptance:** Every intelligence item has a source, date and confidence. Indicators have expiration and review rules. Intelligence cannot directly authorize an attack. A threat report distinguishes confirmed facts from analytical judgment. Threat intelligence can be linked to affected assets and defensive controls.

### DIVISION 02 — External Attack Surface Management
**Purpose:** Understand the organization's externally exposed digital footprint.
**Capabilities:** Approved domain inventory, DNS configuration review, certificate inventory, public service exposure assessment, public cloud asset inventory, approved subdomain discovery, exposed development and staging service detection, public repository exposure review, misconfigured storage detection, exposed administrative interface detection, shadow IT discovery using authorized sources, third-party service dependency mapping, asset ownership verification, exposure change monitoring, external asset risk prioritization.
**Controls:** Only registered and authorized domains and assets may be actively tested. Passive research and active scanning must be separated. Rate limits and scope restrictions are mandatory. No scanning of unrelated third-party infrastructure. Findings must identify the evidence and time of observation.

### DIVISION 03 — Application and Web Security
**Purpose:** Assess application behavior, business logic and web security.
**Coverage:** Injection vulnerabilities, cross-site scripting, cross-site request forgery, server-side request forgery, authentication weaknesses, authorization weaknesses, insecure direct object references, session management, cookie security, CORS policy, content security policy, security headers, file upload and download security, path traversal, deserialization risks, template injection, business logic abuse, rate limiting, account enumeration, password reset workflows, registration and onboarding abuse, administrative access, multi-tenant isolation, API-to-UI consistency, error disclosure, sensitive data exposure, transaction integrity.
**Acceptance:** Test both technical vulnerabilities and business logic. Validate authorization on the server, not merely in the UI. Test cross-user and cross-tenant boundaries. Confirm that failed operations do not partially mutate state. Verify remediation with regression tests.

### DIVISION 04 — API and Integration Security
**Purpose:** Assess every API and integration as a security boundary.
**Coverage:** REST and GraphQL APIs, WebSockets, Webhooks, internal service APIs, broker APIs, payment APIs, AI provider APIs, connector APIs, OAuth and token exchange, API keys, service accounts, request signing, replay protection, idempotency, rate limiting, schema validation, mass assignment, object-level authorization, function-level authorization, pagination and resource exhaustion, API versioning, error handling, webhook authenticity, callback validation, secret leakage, third-party response trust, integration failure behavior.
**Specific HOPEFX requirement:** Every operation that can change orders, balances, positions, permissions, payments, credentials or production state must have a documented authorization and audit path.

### DIVISION 05 — Identity, Authentication and Access Security
**Purpose:** Verify who can access the platform and what they can do.
**Coverage:** User authentication, administrator authentication, MFA, password policies, password reset, session lifecycle, token issuance, token refresh, token revocation, OAuth scopes, RBAC, attribute-based access control, service identity, agent identity, privileged access, break-glass access, account recovery, user deactivation, tenant isolation, privilege escalation, orphaned accounts, dormant credentials, service-account inventory, access reviews, permission drift, secrets rotation, authorization consistency across API routes.
**Acceptance:** No critical operation relies only on frontend hiding or disabled buttons. Revocation takes effect within a defined and tested interval. Privileged actions are logged. Cross-tenant access tests are mandatory. Agent permissions are distinct from human administrator permissions.

### DIVISION 06 — Cloud and Infrastructure Security
**Purpose:** Assess infrastructure configuration, service boundaries and runtime exposure.
**Coverage:** Cloud IAM, network segmentation, security groups, firewall rules, public storage, compute instances, managed databases, key management, logging configuration, container configuration, serverless functions, metadata service exposure, backup configuration, administrative access, infrastructure-as-code, cloud configuration drift, secrets distribution, service-to-service authentication, runtime privilege, unnecessary services, resource quotas, cloud audit trails, recovery architecture.
**Controls:** No tool may receive cloud administrator permissions merely because it is listed in this specification.

### DIVISION 07 — Network and Protocol Security
**Purpose:** Verify network architecture and communication security.
**Coverage:** Network segmentation, service exposure, TLS configuration, certificate validity and expiry, DNS security, routing, firewall rules, internal service communication, network access control, egress control, proxy configuration, VPN security, remote administration, protocol downgrade risks, insecure legacy protocols, network monitoring, unexpected outbound traffic, service discovery, network resilience.
**Controls:** Active scanning must be scope-bound and rate-limited.

### DIVISION 08 — Container, Kubernetes and Runtime Security
**Purpose:** Assess isolation and runtime behavior.
**Coverage:** Container image vulnerabilities, base image provenance, non-root execution, Linux capabilities, Seccomp, AppArmor or SELinux, read-only filesystems, resource limits, container networking, Kubernetes RBAC, pod security, secrets mounting, admission controls, cluster network policies, runtime detection, container escape exposure, Docker socket exposure, privileged workloads, host filesystem exposure, worker lifecycle, image signing, runtime drift.
**Critical requirement:** The ordinary application container and Python sandbox must not be treated as sufficient isolation for hostile native binaries or active offensive tools.

### DIVISION 09 — Database, Storage and Data Integrity Security
**Purpose:** Protect stored information and ensure that data cannot be silently corrupted or improperly accessed.
**Coverage:** Database authentication, database authorization, row-level access, tenant isolation, SQL injection, stored procedure permissions, migration safety, backup encryption, backup access, storage permissions, object storage exposure, data retention, data deletion, data export, audit history, transaction boundaries, concurrent updates, race conditions, integrity constraints, data corruption detection, replication consistency, cache consistency, queue durability, restore verification, sensitive data classification.
**For financial records:** The system must preserve immutable or appropriately controlled transaction history and never silently replace financial truth with a derived display value.

### DIVISION 10 — Software Supply-Chain Security
**Purpose:** Protect source code, dependencies, build systems and deployment artifacts.
**Coverage:** Dependency inventory, vulnerable dependency detection, malicious package detection, typosquatting, dependency confusion, lockfile integrity, package provenance, SBOM generation, build reproducibility, artifact signing, release provenance, CI/CD permissions, runner isolation, build secret exposure, workflow injection, repository branch protection, code review enforcement, commit signing policy, container image provenance, third-party action pinning, vendor risk, license compliance, dependency update policy.

### DIVISION 11 — AI, LLM and Model Security
**Purpose:** Assess AI systems as software, data processors and decision-making components.
**Coverage:** Prompt injection, indirect prompt injection, system prompt disclosure, sensitive context leakage, unsafe tool invocation, excessive agent permissions, insecure output handling, model denial of service, untrusted retrieval content, RAG poisoning, memory poisoning, data exfiltration through outputs, model extraction risks, training data leakage, model supply-chain compromise, inference endpoint abuse, provider routing weaknesses, model substitution, model version drift, evaluation manipulation, guardrail bypass, refusal reliability, tool authorization, agent identity confusion, cross-user memory leakage, cross-tenant context leakage, unsafe code generation, hallucinated tool results, unverified claims of task completion.

### DIVISION 12 — Autonomous Agent and Tool Security
**Purpose:** Ensure that AI agents cannot exceed their authority or be manipulated into unsafe behavior.
**Coverage:** Agent identity, agent permissions, tool discovery, tool invocation, tool argument validation, tool output sanitization, prompt injection through tools, agent-to-agent trust, delegated permissions, approval boundaries, tool chaining, recursive delegation, agent loops, resource exhaustion, memory isolation, agent state persistence, agent cancellation, agent timeout behavior, agent restart behavior, untrusted document processing, external connector permissions, human approval bypass, confused deputy scenarios, unauthorized side effects, agent audit history.
**Required architecture:** Existing AI Core gateway, existing guardrails, existing evaluation layer, existing response cache where appropriate, existing ToolBus as the sole agent-action entry point, typed capability adapters, context-specific authorization, human approval for consequential actions, independent audit and verification. **Do not** create a second generic action bus or a parallel unrestricted capability invocation API.

### DIVISION 13 — Model, Dataset and ML Pipeline Integrity
**Purpose:** Verify that models and their training data are trustworthy and that claimed performance is real.
**Coverage:** Dataset provenance, dataset licensing, data poisoning, label manipulation, training leakage, look-ahead bias, survivorship bias, feature leakage, train/test contamination, model artifact integrity, model hash verification, model registry permissions, training reproducibility, feature schema consistency, model versioning, calibration, drift, OOD detection, performance degradation, backtesting integrity, walk-forward validation, out-of-sample evaluation, regime-specific performance, model rollback, model promotion gates, inference monitoring, prediction auditability.
**For trading models:** Accuracy alone must never be accepted as proof of profitability or edge. Evaluation must include costs, slippage, drawdown, tail risk, calibration, regime sensitivity and out-of-sample performance.

### DIVISION 14 — Malware and Endpoint Resilience
**Purpose:** Assess detection and resilience against malicious software behavior without introducing uncontrolled malware.
**Coverage:** Malware behavior classification, ransomware behavior simulation, persistence detection, suspicious process behavior, file integrity monitoring, endpoint telemetry, command execution detection, credential access detection, suspicious network behavior, EDR coverage, detection rule quality, forensic evidence, containment procedures, recovery testing.
**Controls:** Actual malicious payloads must not be deployed into ordinary application infrastructure.

### DIVISION 15 — Threat Hunting and Detection Engineering
**Purpose:** Verify whether defensive systems can recognize meaningful adversarial behavior.
**Coverage:** Threat hunting, log correlation, detection rule development, detection rule testing, ATT&CK technique mapping, alert quality, false-positive analysis, false-negative analysis, alert prioritization, event enrichment, detection latency, response latency, coverage gaps, detection regression, evidence preservation, detection-as-code, SIEM integration, EDR integration, network detection, application security telemetry, AI-agent behavior telemetry.
**Requirement:** The Red Team must measure not just whether a simulated action succeeds, but whether it is detected, how quickly it is detected and whether the response is effective.

### DIVISION 16 — Fraud, Financial Crime and Social Engineering Defense
**Purpose:** Test the controls that protect users, money and business operations.
**Coverage:** Account takeover scenarios, synthetic identity abuse, payment fraud simulation, refund abuse, duplicate payment attempts, transaction replay, wallet manipulation, suspicious account activity, AML control reachability, fraud rule coverage, account recovery abuse, phishing resilience, business email compromise scenarios, impersonation detection, support workflow abuse, insider-assisted fraud scenarios, privileged user misuse, transaction approval bypass, fraud alert quality.
**Controls:** Testing must use synthetic identities, synthetic transactions and authorized simulation environments. The Red Team must never become a system for carrying out actual fraud, stealing credentials or impersonating real people.

### DIVISION 17 — Financial Trading and Brokerage Security
**Purpose:** Protect the full trading lifecycle and prevent unauthorized or financially incorrect behavior. **This is a mandatory specialist division for HOPEFX.**
**Trading lifecycle coverage:** Market data ingestion, data freshness, data integrity, signal generation, strategy authorization, risk approval, position sizing, order intent creation, order submission, broker acknowledgement, partial fills, full fills, cancellation, rejection, unknown execution outcome, position synchronization, account balance synchronization, margin calculation, P&L calculation, commission and financing, ledger posting, reporting, operator intervention, kill-switch behavior.
**Adversarial financial scenarios:** Duplicate order submission, order submission after timeout, broker accepts an order but response is lost, partial fill followed by cancellation, delayed broker acknowledgement, out-of-order execution events, stale position snapshot, incorrect average fill price, incorrect contract size, incorrect tick value, incorrect currency conversion, margin miscalculation, risk limit bypass, daily drawdown bypass, unauthorized order modification, unauthorized position closure, duplicate ledger posting, missing ledger posting, false successful payment, wallet balance mismatch, incorrect fee calculation, missing commission, incorrect realized/unrealized P&L, paper/live execution divergence, broker reconciliation failure, broker API outage, market data outage, stale strategy input, model artifact substitution, kill-switch bypass, trading activation without approval.
**Mandatory invariants:**
1. No order may be submitted without a durable authorized intent.
2. Retries must not create duplicate economic exposure.
3. Unknown broker outcomes must remain unknown until reconciled.
4. Empty data caused by an error must never be interpreted as confirmed absence of positions or orders.
5. Financial amounts must use suitable decimal representations and validated currency conversions.
6. All instrument specifications must be authoritative and versioned.
7. Risk controls must be enforced at every relevant execution route.
8. A displayed balance must reconcile to its authoritative ledger source.
9. A payment must not be marked successful without verified payment evidence.
10. A kill switch must block all applicable new exposure routes.
11. Live trading must remain disabled until every release gate passes and explicit owner authorization is obtained.

### DIVISION 18 — Payments, Wallets and Digital Asset Security
**Purpose:** Protect monetary transfers, payment flows and digital asset operations.
**Coverage:** Payment authorization, payment provider callbacks, webhook signatures, replay protection, idempotency, refunds, reversals, internal transfers, wallet ledger, address management, transaction references, duplicate references, reconciliation, withdrawal authorization, multi-factor confirmation, privileged financial operations, address substitution, key management, wallet recovery, signing workflow, payment provider outages, settlement delays, false-positive payment states.
**Controls:** Cryptographic private keys, seed phrases and signing secrets must never be exposed to model prompts, normal logs or general-purpose agent context.

### DIVISION 19 — Privacy and Data Protection
**Purpose:** Protect personal, business and sensitive operational information.
**Coverage:** Data inventory, data classification, consent, purpose limitation, data minimization, retention, deletion, access requests, export requests, data subject isolation, cross-tenant leakage, AI prompt leakage, memory leakage, log leakage, analytics leakage, backup retention, third-party data sharing, data residency, encryption, de-identification, pseudonymization, sensitive data discovery, DLP controls, data access audit.
**Controls:** The Red Team must not access private camera feeds, personal communications, private accounts or other sensitive sources without lawful authority and explicit authorization. Public accessibility does not automatically establish permission to collect, monitor or use sensitive information.

### DIVISION 20 — Email, DNS and Domain Security
**Purpose:** Assess the channels commonly used for impersonation, phishing and infrastructure compromise.
**Coverage:** SPF, DKIM, DMARC, domain ownership, DNS configuration, certificate management, subdomain takeover exposure, email gateway security, mailbox access, forwarding rules, suspicious authentication, phishing reporting, impersonation protection, domain expiration, registrar account security, email provider integration.

### DIVISION 21 — Cryptography, PKI and Secrets Management
**Purpose:** Ensure secrets and cryptographic operations remain trustworthy.
**Coverage:** Encryption at rest, encryption in transit, key lifecycle, key rotation, key revocation, certificate lifecycle, HSM integration where appropriate, secret discovery, secret leakage, secret access logging, service credential isolation, signing keys, API tokens, encryption configuration, cryptographic algorithm review, randomness quality, key backup and recovery, key separation, least privilege.
**Controls:** Secret values must be resolved late, outside model context, and redacted before logging or audit persistence.

### DIVISION 22 — Mobile Application Security
**Purpose:** Protect mobile users and mobile integrations where applications exist.
**Coverage:** Secure storage, token storage, device authentication, biometric workflows, deep links, app links, certificate validation, network security, debug exposure, reverse-engineering resistance, root/jailbreak risk handling, local data leakage, screenshot and clipboard exposure, mobile session lifecycle, push notification privacy, mobile update integrity.

### DIVISION 23 — Browser and Frontend Runtime Security
**Purpose:** Protect the user-facing environment and prevent browser-side compromise.
**Coverage:** DOM-based vulnerabilities, cross-site scripting, third-party scripts, content security policy, dependency integrity, browser storage, session exposure, client-side authorization assumptions, web worker security, service worker behavior, PWA cache integrity, sensitive data in local storage, source maps, debug endpoints, clickjacking, UI deception, financial display integrity, chart data provenance, frontend/backend state mismatch.

### DIVISION 24 — Hardware, Firmware and Device Security
**Purpose:** Address hardware and firmware risks where the organization owns, operates or is authorized to assess the devices.
**Coverage:** Device inventory, firmware provenance, secure boot, firmware update integrity, debug interfaces, device credentials, hardware key storage, physical tampering, device communication, IoT exposure, embedded software dependencies, device lifecycle, end-of-life hardware, vendor security advisories.

### DIVISION 25 — Wireless and Radio Security
**Purpose:** Assess authorized wireless infrastructure and connected-device exposure.
**Coverage:** Wi-Fi configuration, wireless authentication, rogue access point detection, wireless segmentation, Bluetooth exposure, device pairing, wireless monitoring, guest network isolation, enterprise wireless access, wireless incident response.
**Controls:** Testing must be limited to networks and devices explicitly authorized for assessment.

### DIVISION 26 — Active Directory and Enterprise Identity
**Purpose:** Assess enterprise directory services where present.
**Coverage:** Directory configuration, privileged groups, service accounts, group policy, authentication paths, trust relationships, delegation, password policy, legacy protocols, privilege escalation exposure, identity lifecycle, directory auditing, recovery and continuity.

### DIVISION 27 — OT and Industrial Security
**Purpose:** Provide a framework for industrial and operational technology assessments if such systems become part of the authorized scope.
**Coverage:** Asset inventory, network segmentation, remote access, protocol security, vendor access, safety controls, monitoring, patch constraints, incident containment, recovery, change control.
**Controls:** No active testing against safety-critical industrial equipment without a separate approved safety case.

### DIVISION 28 — SaaS and Third-Party Service Security
**Purpose:** Understand the security posture of connected business services.
**Coverage:** SaaS inventory, OAuth application review, third-party permissions, data sharing, vendor security posture, tenant configuration, administrative accounts, webhook trust, API key lifecycle, integration failure, contractual security requirements, provider incident exposure, vendor exit and data deletion.

### DIVISION 29 — Insider Threat and Privileged Misuse
**Purpose:** Identify risks created by excessive access, mistakes or malicious misuse.
**Coverage:** Privileged activity, separation of duties, access reviews, unusual access patterns, sensitive data access, financial approval abuse, credential sharing, unauthorized exports, audit log tampering, dormant privileged accounts, emergency access, employee lifecycle, contractor access, administrator accountability.
**Controls:** Testing must be privacy-preserving, lawful and governed. It must not become covert surveillance of individuals.

### DIVISION 30 — Physical Security and Facility Assurance
**Purpose:** Provide a controlled framework for physical security where the organization owns or is authorized to assess the environment.
**Coverage:** Facility access controls, visitor procedures, device storage, server room access, media handling, asset disposal, environmental controls, physical incident response, business continuity, physical access audit.
**Controls:** This division does not authorize access to public or private cameras, buildings or surveillance systems.

### DIVISION 31 — Digital Forensics and Incident Response
**Purpose:** Ensure incidents can be investigated and evidence preserved.
**Coverage:** Incident intake, triage, evidence collection, chain of custody, timeline reconstruction, log preservation, endpoint evidence, cloud evidence, database evidence, identity event reconstruction, financial transaction reconstruction, AI agent trace reconstruction, malware analysis in isolated environments, incident classification, containment, eradication, recovery, post-incident review.

### DIVISION 32 — Ransomware and Destructive Event Resilience
**Purpose:** Verify the ability to withstand and recover from destructive incidents.
**Coverage:** Backup isolation, immutable backups, restore testing, recovery point objectives, recovery time objectives, critical service prioritization, database recovery, key recovery, application rebuild, configuration recovery, credential recovery, incident communications, recovery validation.
**Controls:** The Red Team should use harmless simulations and controlled failure injection, not destructive payloads.

### DIVISION 33 — Business Continuity and Disaster Recovery
**Purpose:** Verify that the organization can continue or recover essential operations.
**Coverage:** Critical service inventory, dependency mapping, recovery priorities, backup integrity, restore drills, failover, queue recovery, database recovery, broker connectivity recovery, market data recovery, AI provider outage behavior, notification outage behavior, secrets recovery, operator escalation, RPO/RTO measurement, recovery evidence.

### DIVISION 34 — Deception and Defensive Traps
**Purpose:** Improve early detection using carefully controlled deception.
**Coverage:** Synthetic canary credentials, canary records, decoy API keys, decoy data objects, honey endpoints, controlled decoy services, unauthorized access detection, alert validation, deception event investigation.
**Controls:** Deception systems must not collect unrelated users' data or create uncontrolled external interactions.

### DIVISION 35 — Purple Team and Security Control Validation
**Purpose:** Connect adversarial testing with defensive improvement.
**Coverage:** ATT&CK coverage mapping, detection validation, control validation, safe adversary emulation, defensive telemetry review, alert quality review, response playbook validation, regression scenarios, detection engineering feedback, remediation verification, control effectiveness measurement.

### DIVISION 36 — Security Architecture and Design Assurance
**Purpose:** Identify structural weaknesses before they become implementation defects.
**Coverage:** Threat modeling, trust-boundary review, attack-path analysis, secure design review, architecture decision review, least privilege, fail-safe defaults, defense in depth, secure state transitions, data flow review, dependency review, abuse-case modeling, resilience review, security debt tracking.

### DIVISION 37 — Vulnerability Research and Responsible Disclosure
**Purpose:** Support controlled research into vulnerabilities affecting owned or authorized systems.
**Coverage:** Vulnerability intake, reproduction, impact assessment, safe proof of concept, root-cause analysis, patch validation, regression tests, responsible disclosure workflow, vendor coordination, remediation tracking, disclosure timeline, evidence preservation.
**Controls:** No unauthorized exploitation, persistence or data access.

### DIVISION 38 — Geospatial, Camera and Connected-Sensor Privacy Assurance
**Purpose:** Protect systems that process location, imagery, cameras and sensor data.
**Coverage:** Camera access authorization, camera integration inventory, sensor ownership, consent and lawful purpose, API access control, stream authentication, recording retention, image metadata, geolocation leakage, facial and biometric data handling, access audit, third-party camera providers, public/private source distinction, unauthorized stream exposure, data deletion, monitoring boundaries.
**Controls:** The Red Team may test a camera integration only when the system owner, scope, legal basis and test method are explicitly authorized. It must not discover or access arbitrary private camera feeds.

### DIVISION 39 — Autonomous Security Research and Adversarial Reasoning
**Purpose:** Give the Red Team the ability to reason deeply rather than simply run scanners.
**Capabilities:** Architecture comprehension, dependency reasoning, attack-path hypothesis generation, threat scenario generation, control mapping, evidence correlation, competing hypothesis evaluation, uncertainty assessment, test planning, safe test selection, result interpretation, root-cause reasoning, remediation planning, independent challenge, continuous learning from verified results.

### DIVISION 40 — Security Economics, Risk and Governance
**Purpose:** Translate technical weaknesses into business decisions.
**Coverage:** Risk quantification, financial exposure, operational impact, customer impact, regulatory exposure, remediation cost, residual risk, risk acceptance, security investment prioritization, control ownership, risk trends, third-party risk, audit readiness, policy compliance, security governance.

---

## 5. THE TWELVE INTELLIGENCE AND OPERATIONAL LAYERS

**Layer 1 — Strategic Intelligence:** Collect and interpret approved threat intelligence, advisories, vulnerabilities, incidents and sector-specific risks.
**Layer 2 — Adversarial Research:** Reason about how a weakness could be exploited within an authorized scope.
**Layer 3 — Specialist Security Laboratories:** Focused environments for application, API, cloud, identity, AI, model, financial, network and other security assessments.
**Layer 4 — Human and Organizational Security:** Assess identity, privilege, process, approvals, social-engineering resilience and insider-risk controls.
**Layer 5 — Technology and Supply-Chain Assurance:** Assess source code, dependencies, build artifacts, vendors, infrastructure and third-party services.
**Layer 6 — Financial and Trading Assurance:** Assess the full order-to-ledger chain and all financial controls. Must be independent enough to challenge assumptions.
**Layer 7 — Privacy and Data Assurance:** Assess data access, handling, retention, deletion, sharing and leakage.
**Layer 8 — Detection and Defensive Engineering:** Measure whether controls recognize and respond to simulated threats.
**Layer 9 — Incident and Resilience Assurance:** Assess containment, investigation, backup restoration and business recovery.
**Layer 10 — AI and Autonomous Systems Assurance:** Assess models, agents, memory, tools, orchestration, providers and autonomous behavior.
**Layer 11 — Execution and Experimentation Infrastructure:** Provide the controlled execution environment for authorized testing.
**Layer 12 — Evidence, Governance and Institutional Learning:** Maintain findings, approvals, test evidence, remediation history, regression cases, metrics and verified lessons.

---

## 6. ADVANCED INTELLIGENCE CAPABILITIES

### 6.1 Adversary reasoning engine
Receive an authorized assessment objective, retrieve relevant architecture, identify trust boundaries, generate attack hypotheses, map controls, evaluate testability, select safest useful test, request approval, collect evidence, update confidence, recommend remediation. Must never invent a successful exploit or claim to have tested an asset when it has not.

### 6.2 Attack-path graph
Build a graph connecting assets, services, APIs, users, roles, service accounts, agents, tools, secrets, databases, financial records, dependencies, vulnerabilities, controls, findings, incidents and test results. Every edge must carry provenance, timestamp, confidence and source. The graph must distinguish confirmed from hypothesized connections.

### 6.3 Multi-agent security council
Use specialist agents as reasoning roles, not independent authorities. No agent can grant itself additional permissions, approve its own high-impact test, or mark its own remediation verified. Agent conclusions must be traceable to evidence. Conflicting conclusions must be retained and resolved explicitly.

### 6.4 Hypothesis and uncertainty management
For every suspected weakness, record: hypothesis, supporting evidence, contradictory evidence, assumptions, confidence, impact if true, testability, test authorization, result, revised confidence. A hypothesis must not become a confirmed vulnerability merely because multiple AI agents repeat it.

### 6.5 Continuous security learning
Learn from verified vulnerabilities, false positives, false negatives, remediation outcomes, regression failures, new attack techniques, changed architecture, new dependencies, incident reviews, detection improvements, model evaluation results. Learning must be versioned and reviewed. Findings should not automatically modify model behavior, permissions or production controls.

### 6.6 Independent challenge and adversarial review
Every critical finding should be challenged by an independent reviewer. The reviewer asks: Is the evidence real? Is the affected asset in scope? Is the result reproducible? Is the impact correctly classified? Is the proposed fix appropriate? Could the test itself have caused the observed behavior? Is the finding already fixed? Does the evidence prove the stated conclusion? Are there alternative explanations?

### 6.7 Red Team self-assessment
The Red Team must assess its own: permissions, identity, tool registry, tool outputs, prompt-injection resistance, memory isolation, evidence integrity, approval enforcement, worker isolation, egress restrictions, secret handling, logging, audit immutability, cancellation behavior, resource limits, model-provider trust, dependency integrity, recovery process. **A Red Team that can bypass its own authorization controls is itself a critical security risk.**

---

## 7. THE IMAGE-REFERENCED TOOLS AND THEIR SAFE CAPABILITY EQUIVALENTS

The twelve names supplied in the original image must be represented in the capability model, but their presence in a list does not establish that a product is genuine, safe, maintained or suitable for installation. The implementation should be based on verified capabilities, not branding.

| Referenced name | Intended capability representation | Required boundary |
|---|---|---|
| WormGPT | Adversarial phishing and malicious-message simulation | Synthetic campaigns and defensive testing only |
| FraudGPT | Fraud-pattern research and fraud-control simulation | No real fraud, theft or credential collection |
| EvilGPT | Adversarial prompt and policy-resilience testing | No unrestricted harmful execution |
| PentestGPT | Authorized penetration assessment assistant | Registered assets and approved scope |
| DarkBERT | Lawful threat-intelligence research | No unauthorized access or illicit data acquisition |
| BlackMamba | Endpoint and malware-behavior emulation | Harmless simulations in isolated labs |
| PoisonGPT | Model, dataset and artifact integrity testing | Controlled synthetic poisoning experiments |
| KaliGPT | Guided security-tool orchestration | Approved tools and isolated targets |
| GPTShield | LLM guardrail and AI security evaluation | No bypass of production safeguards |
| AIM-Hacker | AI security assessment workspace | Authorized AI systems only |
| DarkMentor | Security education and specialist mentoring | Safe instruction and defensive outcomes |
| CodeXploit | Source-code vulnerability analysis and fix validation | No unauthorized exploitation |

**Before adopting any named external project:** verify official project identity, source repository and publisher, license and terms, dependencies, installation scripts, network behavior, permission requirements, data handling, maintenance activity, supply-chain risk, test in isolation, approve or reject the adapter. Unverified tools must remain catalogued or review-required. Cataloguing a tool must never install or execute it.

---

## 8. TOOL AND FRAMEWORK INTEGRATION CATALOG

**Candidates for technical evaluation, not automatic installation instructions.**

- **Application and code security:** Semgrep, CodeQL, OWASP ZAP, Nuclei (strict scope), Bandit, Ruff, dependency scanners, secret scanners.
- **Cloud and infrastructure:** Prowler, ScoutSuite, Trivy, Checkov, KICS, cloud-native posture services.
- **Network and detection:** Nmap, testssl.sh, Zeek, Suricata, Falco, Sigma.
- **AI and agent security:** Garak, PyRIT, Promptfoo, Inspect AI, AgentDojo, OWASP GenAI resources, MITRE ATLAS.
- **Threat intelligence:** MISP, OpenCTI, STIX/TAXII, MITRE ATT&CK, MITRE D3FEND, CISA KEV.
- **Supply-chain and artifact integrity:** Syft, Grype, Trivy, OpenSSF Scorecard, SLSA, artifact signing.
- **Malware and forensic analysis:** YARA, Sigma, Ghidra, Velociraptor, approved sandboxes.
- **Adversary emulation:** MITRE CALDERA, other approved emulation frameworks.

**Integration selection criteria:** official identity, license, maintenance, security history, dependency risk, execution model, network requirements, data handling, secret handling, permissions, output quality, false-positive behavior, API availability, resource requirements, compatibility, cost, operational ownership, upgrade and rollback strategy. Do not duplicate capabilities already provided by existing CI, security scanning, monitoring or capability-adapter systems.

---

## 9. REFERENCE ARCHITECTURE AND INTEGRATION INTO AI CORE

The Red Team should be a governed capability domain within the existing AI Core architecture. It must not become a competing AI hub.

### 9.1 Logical architecture
- **User and operator interface:** Red Team workspace, assessment overview, asset inventory, threat intelligence, findings, attack-path visualization, test plans, approval queue, evidence viewer, remediation tracker, coverage and risk metrics.
- **AI Core services:** Existing AI gateway, guardrails, evaluation layer, response cache, ToolBus, memory and retrieval services.
- **Red Team orchestration:** Assessment planner, threat intelligence coordinator, specialist task routing, policy decision point, approval workflow, execution scheduler, evidence collector, finding normalizer, verification coordinator.
- **Capability adapter layer:** Typed, provider-neutral adapters, adapter metadata, lifecycle management, health reporting, context authorization, capability discovery, version and provenance tracking.
- **Execution layer:** Read-only connectors, reference-data adapters, static analyzers, approved scanners, isolated workers, synthetic test environments, disposable lab infrastructure.
- **Evidence and governance:** Findings database, append-only audit integration, evidence object storage, test result records, approval records, remediation records, verification records, metrics and reporting.

### 9.2 Existing architectural constraints
- ToolBus remains the only agent-action entry point.
- Do not create a parallel generic capability.invoke route.
- Catalog metadata must not install or execute software.
- Broker direct use must remain within the approved policy boundary.
- Adapter lifecycle operations must be typed and validated.
- Context-specific authorization must be explicit.
- Secret values must not be passed through model prompts or ordinary logs.
- External tool output must be treated as untrusted input.
- The ordinary Python sandbox is not a kernel-level security boundary.
- Active binaries and unrestricted network tools must not be enabled without a separate worker architecture.

### 9.3 Adapter lifecycle
Every adapter should support: Describe, Review, Install (if authorized), Health, Invoke (if authorized), Remove (if authorized). States: Catalogued, Review required, Installable, Installed, Healthy, Authorized for context, Blocked or unavailable. A healthy adapter is not automatically authorized. An installed adapter is not automatically trusted. A catalog entry is not an executable tool.

### 9.4 Execution worker architecture
Before active tools are enabled, establish a separately isolated worker design with: dedicated worker identity, non-root execution, disposable/isolated environments, no host Docker socket, no privileged host access, no unrestricted host filesystem, no production secrets by default, explicit target allowlists, egress allowlists, DNS restrictions, network segmentation, CPU/memory quotas, execution time limits, process limits, file size limits, artifact scanning, signed worker images, immutable execution metadata, complete audit trail, emergency termination, worker cleanup, post-execution verification.

---

## 10. SAFETY, AUTHORIZATION AND OPERATING MODES

**Mode 1 — Intelligence:** Read approved documentation, analyze approved telemetry, research public advisories, map known assets, build hypotheses, generate reports, identify potential risks. No active testing or external side effects.

**Mode 2 — Read-only assessment:** Inspect registered assets, read authorized configuration, analyze source code, review access controls, inspect approved logs, run approved non-invasive checks. No state-changing operations.

**Mode 3 — Controlled simulation:** Synthetic accounts, synthetic financial transactions, local test applications, isolated environments, harmless attack emulation, controlled fault injection, defensive detection tests. Must use approved test scope and execution boundaries.

**Mode 4 — Active authorized testing:** Disabled by default. Requires named asset owner, written scope, explicit authorization, test window, approved methods, rate limits, emergency contact, stop conditions, data-handling plan, evidence plan, rollback or recovery plan, independent review for high-impact tests.

### 10.1 Prohibited default behavior
The Red Team must not: attack arbitrary public targets, access arbitrary private cameras, steal credentials, execute real fraud, deploy uncontrolled malware, exfiltrate real user data, modify production financial records, submit unauthorized broker orders, bypass production kill switches, use production secrets in general-purpose model context, install unverified offensive tools, execute arbitrary commands through an unrestricted agent, treat public accessibility as authorization, escalate privileges outside an approved test scope, continue after a stop condition is reached.

### 10.2 Emergency stop
The system must support: stop all new assessments, cancel queued work, terminate active workers, revoke temporary credentials, block new outbound connections, preserve evidence, record who initiated the stop, prevent automatic restart until reviewed. The emergency stop must not depend on the same potentially compromised agent or worker that it is intended to stop.

---

## 11. FINDING, RISK AND REMEDIATION MANAGEMENT

Every finding must use a consistent schema with required fields: Finding ID, Title, Description, Affected asset, Affected environment, Asset owner, Vulnerability class, Threat scenario, Preconditions, Reproduction steps, Evidence, Confidence, Severity, Business impact, Financial impact where relevant, Data sensitivity, Exposure, Exploitability, Existing mitigations, Related controls, Related attack techniques, Recommended remediation, Compensating controls, Assigned owner, Target date, Status, Approval requirements, Verification method, Regression test reference, Closure evidence.

**Remediation workflow:** Finding discovered → Evidence reviewed → Scope confirmed → Severity assessed → Owner assigned → Remediation planned → Change reviewed → Regression test added → Fix implemented → Targeted tests executed → Independent retest performed → Evidence attached → Residual risk recorded → Finding closed or formally accepted. High-risk findings must not be closed based only on a code change or a developer statement.

---

## 12. SECURITY TEST SCENARIO LIBRARY

The Red Team needs a permanent, versioned scenario library. Each scenario must include: Scenario ID, Threat objective, Affected domain, Required environment, Preconditions, Authorization level, Safe test method, Expected defensive behavior, Failure conditions, Evidence requirements, Cleanup, Regression mapping.

**Scenario categories:** Identity, Application and API, AI and agent, Infrastructure, Financial, Privacy, Resilience.

---

## 13. TESTING AND QUALITY ENGINEERING

**Testing levels:** Unit, integration, contract, API, authorization, security regression, static analysis, dynamic analysis, dependency analysis, secret scanning, container scanning, IaC scanning, browser, end-to-end, failure-injection, recovery, performance and resource, model evaluations, agent evaluations, purple team exercises, independent penetration assessment.

**Quality requirements:** Every critical finding should have a reproducible test. Every remediation should include regression coverage. Critical authorization paths must be tested negatively and positively. Tests must assert meaningful outcomes. Security gates must fail when required checks are unavailable. Skipped tests must be reported. Flaky tests must be tracked. Test results must identify the exact commit.

---

## 14. SECURITY OBSERVABILITY AND FORENSIC EVIDENCE

**Required event fields:** Event ID, Timestamp, Actor, Agent identity, Service identity, Target asset, Assessment ID, Capability ID, Adapter version, Environment, Authorization context, Approval reference, Action category, Outcome, Error classification, Correlation ID, Evidence reference, Integrity metadata. Do not log secret values, authentication tokens or unnecessary personal information.

**Required metrics:** Assets inventoried, assets with owners, assets with unknown exposure, critical vulnerabilities, high-risk vulnerabilities, mean time to triage/remediate/verify, recurrence rate, false-positive rate, detection coverage, detection latency, response latency, failed assessments, blocked unauthorized actions, adapter health, worker isolation failures, evidence completeness, recovery success rate, regression test pass rate. Metrics must be derived from actual records and events, not hardcoded readiness values.

---

## 15. DATA MODEL AND RECORD KEEPING

The system should define durable records for: Assets, Asset relationships, Trust boundaries, Identities, Threat intelligence, Threat scenarios, Attack hypotheses, Attack paths, Assessments, Assessment scope, Approvals, Test plans, Test executions, Workers, Tool adapters, Adapter versions, Findings, Evidence artifacts, Remediation tasks, Verification records, Regression tests, Controls, Control mappings, Incidents, Lessons learned, Risk acceptances, Exceptions, Audit events.

**Design rules:** Use durable identifiers, preserve historical versions, avoid silently overwriting evidence, maintain referential integrity, use transactional state changes, record provenance, separate sensitive secrets from ordinary records, define retention and deletion policies, ensure audit records cannot be modified by ordinary assessment agents, provide export and recovery procedures.

---

## 16. FRAMEWORK AND CONTROL MAPPING

**Candidate references:** NIST CSF 2.0, NIST SP 800-61 Rev. 3, NIST SP 800-161 Rev. 1, NIST AI RMF, NIST SSDF, MITRE ATT&CK, MITRE D3FEND, MITRE ATLAS, OWASP ASVS, OWASP API Security Top 10, OWASP GenAI guidance, OWASP Agentic AI guidance, CIS Controls, SLSA, OpenSSF guidance, ISO/IEC 27001, ISO/IEC 42001, PCI DSS, financial-sector rules, TIBER-EU.

For each control, record: Framework, Control identifier, Applicability, Asset or process, Implementation, Evidence, Test, Result, Owner, Gap, Remediation, Review date.

---

## 17. RED TEAM INTERFACE AND USER EXPERIENCE

The interface should be professional, operational and evidence-centered. Not a decorative collection of agent cards.

**Main workspace:** Current security posture, critical unresolved findings, active assessments, approval requests, asset coverage, threat intelligence updates, attack-path risks, detection performance, remediation status, adapter health, worker status, evidence completeness.

**Finding details:** What happened, why it matters, what asset is affected, how it was discovered, what evidence supports it, how confident the system is, what the business impact is, what the recommended fix is, who owns the fix, whether it has been independently verified.

**Attack-path visualization:** Entry point, identity, service, privilege, data, trust boundary, vulnerability, control, potential impact, evidence status. Clearly distinguish confirmed from inferred relationships.

**Operational controls:** Scope selection, environment selection, assessment scheduling, approval workflow, pause, cancel, emergency stop, evidence review, remediation assignment, retest, audit history. No consequential action should be triggered merely by opening a page or viewing a report.

---

## 18. PRIORITIZATION AND IMPLEMENTATION ROADMAP

**Phase 0 — Repository and governance reconciliation**
**Phase 1 — Security asset and trust-boundary inventory**
**Phase 2 — Governance, authorization and evidence foundations**
**Phase 3 — Read-only intelligence and assessment**
**Phase 4 — AI and agent security**
**Phase 5 — Financial and trading assurance**
**Phase 6 — Isolated execution infrastructure**
**Phase 7 — Controlled active assessment**
**Phase 8 — Purple Team and continuous validation**
**Phase 9 — Advanced intelligence and continuous improvement**

---

## 19. ACCEPTANCE CRITERIA FOR THE COMPLETE RED TEAM

**Gate A — Governance:** Owner directives reconciled, repository and branch confirmed, scope and ownership documented, assessment modes enforced, approval workflow tested, emergency stop tested, risk acceptance process documented.

**Gate B — Architecture:** Existing AI Core architecture reused, ToolBus preserved, no duplicate generic action bus, adapter lifecycle verified, context authorization verified, worker architecture reviewed, secret handling verified, audit integration verified.

**Gate C — Asset and intelligence coverage:** Asset inventory created, trust boundaries mapped, dependencies mapped, sensitive data mapped, threat intelligence provenance enforced, framework mappings recorded, attack-path evidence tracked.

**Gate D — Application and infrastructure security:** Application security tests run, API security tests run, identity tests run, cloud and infrastructure reviews run, database and storage tests run, supply-chain checks run, network boundaries reviewed.

**Gate E — AI and agent security:** Prompt-injection evaluations run, tool authorization tests pass, memory isolation tests pass, agent identity tests pass, provider failure tests pass, model integrity checks pass, evaluation integrity verified.

**Gate F — Financial assurance:** Durable order intent verified, idempotency verified, broker reconciliation verified, partial-fill behavior verified, financial calculations verified, ledger integrity verified, risk enforcement verified, kill switch verified, paper trading behavior verified, live trading remains gated.

**Gate G — Execution safety:** Worker isolation proven, egress restrictions proven, scope restrictions proven, resource limits proven, worker cleanup proven, emergency termination proven, no production credentials exposed.

**Gate H — Detection and response:** Relevant telemetry exists, detection scenarios run, alert quality measured, response playbooks tested, evidence preservation tested, recovery procedures tested.

**Gate I — Remediation and verification:** Findings have owners, critical findings have remediation plans, regression tests exist, independent retests performed, residual risks documented, closure evidence retained.

**Gate J — Operational readiness:** Monitoring operational, adapter health visible, worker health visible, audit trail durable, backup and recovery tested, documentation current, on-call ownership defined, operational runbooks available.

A failed critical gate blocks the relevant operating mode. Documentation completeness cannot override a failed technical gate.

---

## 20. MEASUREMENT AND PERFORMANCE INDICATORS

| Area | Measurement |
|---|---|
| Asset discovery | Percentage of in-scope assets inventoried and owned |
| Trust boundaries | Percentage of critical boundaries mapped and verified |
| Vulnerability management | Critical and high findings by age and owner |
| Remediation | Time from discovery to verified closure |
| Regression | Percentage of fixed findings protected by regression tests |
| Detection | Percentage of tested scenarios detected |
| Response | Time from detection to containment |
| Evidence | Percentage of findings with reproducible evidence |
| AI security | Evaluated attack scenarios and failure rates |
| Tool security | Unauthorized invocations blocked |
| Worker security | Isolation and egress tests passed |
| Financial assurance | Financial invariants verified |
| Resilience | Successful restore and recovery exercises |
| Supply chain | Critical dependencies with provenance and risk review |
| Governance | Assessments with valid scope and approval records |
| Quality | False-positive and false-negative rates |

Targets must be established only after a reliable baseline exists. Do not invent a high coverage percentage or claim full coverage based on a list of capabilities.

---

## 21. REQUIRED OPERATIONAL DOCUMENTATION

1. Red Team Master Specification.
2. Red Team Architecture Decision Record.
3. Red Team Asset Inventory.
4. Trust Boundary Register.
5. Red Team Threat Model.
6. Capability and Adapter Register.
7. Tool Approval Register.
8. Authorized Assessment Scope Register.
9. Red Team Risk Register.
10. Finding and Evidence Schema.
11. Assessment Runbook.
12. Active Testing Authorization Procedure.
13. Worker Isolation Specification.
14. Egress Control Specification.
15. Secret Handling Specification.
16. Emergency Stop Runbook.
17. Incident Response Runbook.
18. Forensic Evidence Procedure.
19. Remediation and Retest Procedure.
20. AI and Agent Security Evaluation Plan.
21. Financial Adversarial Assurance Plan.
22. Supply-Chain Assurance Plan.
23. Privacy and Data Protection Assessment.
24. Detection Engineering Plan.
25. Purple Team Exercise Plan.
26. Backup and Recovery Test Plan.
27. Red Team Self-Assessment Plan.
28. Security Metrics Specification.
29. Tool and Dependency Review Procedure.
30. Release and Operational Readiness Checklist.

Do not create duplicate documents if an existing approved document already serves the purpose. Reconcile and link existing documents instead.

---

## 22. HOPEFX-SPECIFIC PRIORITY WORK

### 22.1 Order management and broker reconciliation
Verify: durable intent before submission, idempotency, broker order identity, broker acknowledgement state, partial and full fills, cancellation and rejection, unknown outcomes, restart recovery, position reconciliation, order reconciliation, event ordering, outbox and transaction guarantees, operator escalation, audit history.

### 22.2 Financial integrity
Verify: monetary precision, decimal arithmetic, instrument specifications, contract size, tick size and value, volume precision, margin, currency conversion, fees, realized and unrealized P&L, ledger posting, wallet transactions, payment callbacks, duplicate references, reconciliation, displayed financial values.

### 22.3 Risk controls
Verify: risk gate reachability, buy and sell symmetry, position sizing, daily drawdown, exposure limits, CVaR or other tail-risk controls, kill switch, strategy-level restrictions, API route enforcement, broker adapter enforcement, emergency stop behavior.

### 22.4 AI Core and model integrity
Verify: provider routing, guardrails, evaluations, response cache, ToolBus, adapter permissions, memory isolation, model provenance, data leakage, walk-forward testing, out-of-sample validation, calibration, drift, inference, operator controls.

### 22.5 Paper trading
Verify: trade creation, trade visibility, account balance changes, equity and P&L, position state, chart data, order history, fees and spreads, restart behavior, brokerless operation where supported, consistency between displayed and persisted records.

---

## 23. GOVERNANCE AND CHANGE CONTROL

1. Preserve existing working capabilities.
2. Do not silently delete or replace existing security features.
3. Do not create duplicate registries.
4. Do not create a competing AI hub.
5. Do not introduce unrestricted command execution.
6. Do not enable live financial operations.
7. Do not alter production controls without authorization.
8. Do not rotate credentials without authorization.
9. Do not perform destructive migrations without approval.
10. Do not switch branches without authorization.
11. Do not discard existing working-tree changes.
12. Do not push to an unapproved branch.
13. Do not mark historical findings complete without current evidence.
14. Do not claim a test ran unless it actually ran.
15. Do not claim an integration works merely because its adapter exists.
16. Preserve historical findings and decisions.
17. Update the canonical register and relevant specialist register.
18. Record exact commit and test evidence.
19. Obtain independent review for consequential security changes.
20. Keep live trading NO-GO until its independent financial and operational release gates pass.

---

## 24. THE MASTER GAP-DISCOVERY METHOD

For every asset and business process, ask: What is it? Who owns it? Where does it run? What data does it handle? Who can access it? What does it trust? What trusts it? What external services does it depend on? What happens if it is compromised? What happens if it becomes unavailable? What happens if its output is wrong? What happens if it is manipulated? What controls protect it? How are those controls tested? What telemetry proves the controls work? How is the system recovered? Who approves consequential changes? What evidence closes a finding?

For every control, ask: Does it exist? Is it enabled? Is it reachable? Is it enforced at the correct boundary? Can it be bypassed through another route? Does it fail safely? Is it observable? Is it tested? Is the test meaningful? Does it survive restart? Does it work across multiple workers? Does it protect every relevant environment? Can an independent reviewer verify it?

For every proposed tool, ask: Is it real and identifiable? Is it necessary? Is an equivalent already present? Is it maintained? Is it safe? Is it compatible? Does it need active execution? What permissions does it require? What data does it access? What happens if it is compromised? How will its output be verified? How will it be updated or removed?

---

## 25. IMMEDIATE ENGINEERING WORK ORDER

**Workstream A — Establish repository truth**
**Workstream B — Establish the Red Team baseline**
**Workstream C — Establish architecture and governance**
**Workstream D — Verify the highest-risk HOPEFX controls**
**Workstream E — Build the first useful Red Team release**
**Workstream F — Prove active testing safety**

---

## 26. FINAL DEFINITION OF DONE

The HOPEFX/Arena Red Team is not complete when it has forty specialist divisions, hundreds of tools, multiple AI agents or an impressive interface.

It is complete only to the extent that it can demonstrate all of the following:

1. It understands the authorized environment.
2. It knows which assets and processes it is allowed to assess.
3. It can reason about relevant threats.
4. It can identify weaknesses without inventing evidence.
5. It can test approved systems safely.
6. It cannot silently exceed its authority.
7. It protects secrets and sensitive information.
8. It produces reproducible findings.
9. It measures whether defensive controls work.
10. It supports practical remediation.
11. It independently verifies fixes.
12. It creates regression protection.
13. It maintains durable audit evidence.
14. It recovers from failures.
15. It can assess its own security.
16. It improves continuously without weakening governance.

The intended outcome is an institutional-grade adversarial assurance capability that continuously challenges the security, correctness, resilience and trustworthiness of HOPEFX and Arena.

The Red Team must be intelligent enough to discover weaknesses, disciplined enough to prove them, restricted enough to remain safe, and independent enough to challenge its own conclusions.

---

## 27. SOURCE AND RECONCILIATION NOTES

This specification consolidates the Red Team capability discussions, the twelve tool names supplied by the owner, the previously proposed specialist divisions and intelligence layers, and the known HOPEFX/Arena architectural constraints.

**Carried forward as reconciliation requirements:**
- HOPEFX_MASTER_PROJECT_REGISTER.md is the canonical project control document.
- AI Core is the approved main AI surface; a competing retired AI Hub must not be revived.
- ToolBus remains the sole agent-action entry point.
- Capability-adapter metadata must not install or execute software.
- Active offensive tools require a separately isolated worker boundary.
- Consequential actions remain approval-gated.
- Historical findings must be revalidated against the current designated branch.
- Financial and trading release gates remain independent of Red Team feature completion.
- Live trading remains NO-GO until the required financial, risk, broker, operational and release evidence is verified and the owner explicitly authorizes activation.

**Important limitation:** This document is a consolidated target-state specification, not a completed repository audit. The current designated branch, current implementation status of every specialist capability, current adapter lifecycle state, worker isolation, test results and runtime behavior must still be inspected and verified. No code changes, repository writes, commits or pushes are implied by this document.

**Canonical update requirement:** Reconcile this specification into the existing master project register and relevant specialist registers without deleting historical findings, overwriting existing work or creating a competing source of truth.
