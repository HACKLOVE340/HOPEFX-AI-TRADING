# Open-weight model licence review: addendum, 2026-12-03

**Status:** Verified by the orchestrator against live text on 2026-12-03: Codestral s3.2 quote, NVIDIA 'An output is not a Derivative Model', Gemma host redirect to gemma.ai. NOT independently verified: Gemma s1.1(e) and PUP finance wording, Gemma 4 Apache-2.0, Falcon clause numbers, NVIDIA revocation/update wording. This is not legal advice.

> **Technical reading of licence text, not legal advice.** It authorises no download, no
> rented-GPU run, no fine-tune and no distillation. Items marked LAWYER need a qualified
> reader. It does not change `ml/model_manifest/manifest.json`.

Addendum to `docs/ai/research/MODEL_LICENCE_REVIEW_2026-12-03.md`, which could not read four
licences. Each is now read from its text. Everything below is quoted from fetched text only.
Where a clause was not read, this file says so. No model weights were downloaded.

## 0. Sources and fetch log (all fetched 2026-12-03)

| Licence | URL fetched | Method | Result |
|---|---|---|---|
| Gemma Terms of Use | `https://ai.google.dev/gemma/terms` | Firecrawl scrape (curl via the session proxy returned 403 for `ai.google.dev` and for HF raw) | Content returned under `https://gemma.ai/resources/terms/`, "Last modified: April 1, 2026". Read in full. |
| Gemma Prohibited Use Policy | `https://ai.google.dev/gemma/prohibited_use_policy` | Firecrawl | Content returned under `https://gemma.ai/resources/prohibited-use/`, "Last modified: February 21, 2024". Read in full. |
| Gemma 4 licence | `https://ai.google.dev/gemma/apache_2` | Firecrawl | `https://gemma.ai/resources/apache-2/`. Full Apache License 2.0 text. |
| Codestral (MNPL-0.1) | `https://mistral.ai/licenses/MNPL-0.1.md` (HF card links `https://mistral.ai/licences/MNPL-0.1.md`) | curl | 200, read in full. Title "Mistral AI Non-Production License". The HF card for `mistralai/Codestral-22B-v0.1` (raw README) says `license: other`, `license_name: mnpl`. |
| NVIDIA Open Model License | `https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/` | curl | 200, read in full. "Last Modified: October 24, 2025". |
| NVIDIA Trustworthy AI terms (incorporated by the licence) | `https://www.nvidia.com/en-us/agreements/trustworthy-ai/terms/` | curl | 200, read in full. "Last Modified: June 27, 2024". |
| Falcon licences | `https://falconllm.tii.ae/falcon-terms-and-conditions.html` | curl | 200. One page carrying Falcon 2 11B, Falcon 180B, Falcon Mamba 7B and "Falcon 3 TII Falcon License" (December 2024). Read in full. |
| Falcon AUP | `https://falconllm.tii.ae/acceptable-use-policy.html` | Firecrawl | Read in full. Headed "Falcon 180B TII License Version 1.0, September 2023". |
| Card metadata only | HF raw READMEs for `tiiuae/Falcon3-7B-Instruct`, `tiiuae/Falcon-H1-7B-Instruct`, `nvidia/NVIDIA-Nemotron-Nano-9B-v2`, `nvidia/Llama-3_1-Nemotron-Ultra-253B-v1` | curl | YAML licence fields and the "governing terms" lines only. |

**Caveats on provenance.** Two of the sources need a lawyer to confirm they are authoritative:

1. `ai.google.dev` could not be reached directly. Firecrawl's scrape of `ai.google.dev/gemma/terms` rendered content at `gemma.ai/resources/...`, a different hostname, authored "Google DeepMind". The text is internally coherent and is the Google Gemma Terms in structure. Confirm the canonical host.
2. The Falcon page has no section numbers in the stripped text, and the Falcon AUP page I could read is the Falcon 180B one.

## 1. Gemma (Gemma 1, 1.1, 2, 3, 3n, CodeGemma, PaliGemma, etc.)

The Appendix list covers Gemma 1, 1.1, 2, 3, 3n, FunctionGemma, EmbeddingGemma, PaliGemma 1 and 2, ShieldGemma, CodeGemma, RecurrentGemma, T5Gemma, VaultGemma, TranslateGemma and others. **Gemma 4 is not on it** (see 1b).

**1. Train or distil another model from outputs? Logit-level and text-level.**
It is permitted, but the student becomes a Gemma "Model Derivative" and inherits the terms.

- Section 1.1(e): "'Model Derivatives' means all (i) modifications to Gemma, (ii) works based on Gemma, or (iii) any other machine learning model which is created by transfer of patterns of the weights, parameters, operations, or Output of Gemma, to that model in order to cause that model to perform similarly to Gemma, including distillation methods that use intermediate data representations or methods based on the generation of synthetic data Outputs by Gemma for training that model. For clarity, Outputs are not deemed Model Derivatives."
  - "intermediate data representations" covers logit-level distillation.
  - "generation of synthetic data Outputs by Gemma for training that model" covers text-level distillation.
  - The text-level clause conflicts in tone with the last sentence ("Outputs are not deemed Model Derivatives"). The model trained on them is the Derivative, the output text is not.
- Section 3.1: redistribution of Model Derivatives needs the use restrictions "as an enforceable provision", a copy of the Agreement, modified-file notices, and a Notice file. Section 3.1 also allows your own "additional or different terms" if they "must not conflict".
- Section 3.3: "Google claims no rights in Outputs you generate using Gemma."

**2. Commercial use?** The Terms contain no non-commercial clause. Section 3.1 allows reproduction and Distribution, and "Distribution" includes hosted services (Section 1.1(b)). No revenue condition appears.

**3. Field-of-use.** Section 3.2: "You must not use any of the Gemma Services: 1. for the restricted uses set forth in the Gemma Prohibited Use Policy ... which is hereby incorporated by reference ... or 2. in violation of applicable laws and regulations." The Prohibited Use Policy (Last modified February 21, 2024) contains these finance-relevant lines:

- "2.2. Engagement in the illegal or unlicensed practice of any vocation or profession including, but not limited to, legal, medical, accounting, or financial professional practices."
- "3.3. Misleading claims of expertise or capability made particularly in sensitive areas (e.g. health, finance, government services, or legal);"
- "3.4. Making automated decisions in domains that affect material or individual rights or well-being (e.g., finance, legal, employment, healthcare, housing, insurance, and social welfare);"
- "3.6. Engaging in the unauthorized or unlicensed practice of any profession including, but not limited to, financial, legal, medical/health, or related professional practices."

Item 3.4 names finance and "automated decisions" with no carve-out for the user's own funds. LAWYER: whether an owner-only, own-account trading signal system is "automated decisions in domains that affect material or individual rights". The text does not say. The restriction flows to every Model Derivative via Section 3.1(1).

**4. Same licence, naming, attribution on derived models?** Yes. Section 3.1(1) to (4): include Section 3.2 restrictions "as an enforceable provision in any agreement"; "provide all third party recipients of Gemma or Model Derivatives a copy of this Agreement"; modified-file notices; and, for Distributions other than hosted services, a Notice file: "Gemma is provided under and subject to the Gemma Terms of Use found at gemma.ai/resources/terms". No naming rule found. These duties attach on Distribution, which an owner-only private use may not trigger. LAWYER to confirm that "Distribution" excludes internal use.

**5. Revenue or user thresholds?** None found in the text.

**6. Unilateral change or termination?**
- Section 3.2: "To the maximum extent permitted by law, Google reserves the right to restrict (remotely or otherwise) usage of any of the Gemma Services that Google reasonably believes are in violation of this Agreement."
- Section 4.5: "Google may terminate this Agreement if you are in breach of any term of this Agreement. Upon termination ... you must delete and cease use and Distribution of all copies of Gemma and Model Derivatives in your possession or control."
- Section 4.1: "Google may update Gemma from time to time." (This is about the model, not the Terms.)
- The Prohibited Use Policy says "Google reserves the right to update this Gemma Prohibited Use Policy from time to time." No clause in the Terms text lets Google amend the Terms themselves, but the incorporated Policy is amendable, so the effective field-of-use can change.
- The Terms page says "Previous versions of these Terms are archived here" (`https://gemma.ai/resources/terms-archive/`). **Not read.** Whether a model downloaded under an older version keeps that version is not answered by the text I read.

**Verdict as distillation teacher: NEEDS LAWYER (lean NO for a trading platform).** The text permits it, but the student inherits Section 3.2 and the Policy's finance and automated-decision lines, which Google can update. Directive 63.3 already sends Gemma to the owner.

### 1b. Gemma 4 (resolves the open item in the earlier review)

The Gemma Terms page states: "For Gemma 4 terms, see the Gemma 4 license" and links `https://gemma.ai/resources/apache-2/`. That page is the unmodified Apache License 2.0 text (Sections 1 to 9, "END OF TERMS AND CONDITIONS"; `ai.google.dev/gemma/apache_2`, fetched 2026-12-03). Apache-2.0 has no output restriction, no field-of-use clause and no revenue threshold.

**Verdict as teacher: YES**, for repos whose own LICENSE or card names Apache-2.0. This closes the earlier review's "NEEDS OWNER REVIEW until the linked licence page is read" for Gemma 4. Still confirm per repo at the pinned revision, because the Gemma Terms Appendix shows Google runs two regimes side by side, and a repo can sit on either.

## 2. Codestral (Codestral-22B-v0.1, MNPL-0.1)

**Verdict as teacher: NO.** It is a non-production licence.

**1. Train or distil from outputs?**
- Section 9 "Derivative" excludes outputs: "For the avoidance of doubt, Outputs are not considered as Derivatives under this Agreement." Section 4.2: "We claim no ownership rights in and to the Outputs. You are solely responsible for the Outputs You generate and their subsequent uses in accordance with this Agreement."
- But Section 3.2 limits all use of the Model: "You shall only use the Mistral Models and Derivatives (whether or not created by Mistral AI) for testing, research, Personal, or evaluation purposes in Non-Production Environments".
- "Non-Production Environment" is defined as use that "expressly excludes live, real-world conditions, commercial operations, revenue-generating activities, or direct interactions with or impacts on end users". The definition lists "training" and "internal evaluation (other than any internal usage by employees in the context of the company's business activities)" as possible non-production settings.
- So generating teacher data in a research setting is arguably in scope. A student that then serves a live trading or revenue-generating platform is not a non-production use of "Derivatives" if the student counted as a Derivative. The text does not say a student trained on Outputs is or is not a Derivative, except that Outputs themselves are not.
- Logit-level distillation (using the Model's weights or logits) is use of the Model and falls squarely under Section 3.2.

**2. Commercial use?** No. Section 3.2: "You shall not supply the Mistral Models or Derivatives in the course of a commercial activity, whether in return for payment or free of charge, in any medium or form, including but not limited to through a hosted or managed service (e.g. SaaS, cloud instances, etc.), or behind a software layer." Section 3.3: other uses need a licence from Mistral AI, "in Mistral AI's sole discretion" (license@mistral.ai).

**3. Field-of-use.** No financial-specific clause. The restriction is non-production, non-commercial. "Personal" means "solely for personal, non-profit and non-commercial purposes and ... not directly or indirectly connected to any commercial activities, business operations, or employment responsibilities", and "any activity that is intended to generate revenue" is excluded.

**4. Derived models.** Section 2.3: Derivatives "made by or for You" may be Distributed under additional or different terms, but "the use and modification of Mistral Model and/or Derivatives made by or for Mistral AI shall remain governed by" the Agreement. Section 4.3: "any Derivatives that You may create ... shall be subject to the restrictions set out in Section 3". Section 2.2: keep the Notice "Licensed by Mistral AI under the Mistral AI Non-Production License". Section 2.3: prominent notice that You modified the model. Section 3.1: no implying Mistral endorsement.

**5. Thresholds.** None. The line is production versus non-production.

**6. Change or termination.** Section 7.2: Mistral "may terminate this Agreement at any time if You are in breach"; on termination "cease to use all Mistral Models and Derivatives and ... permanently delete any copy". Section 7.3: licence ends immediately if You sue alleging the Model infringes. No unilateral amendment clause found.

**Note on scope.** This reading covers the MNPL-0.1 text only. Other Mistral releases (Codestral Mamba, Codestral 25.xx API) are different artifacts and were not examined.

## 3. NVIDIA Nemotron (NVIDIA Open Model License, Last Modified October 24, 2025)

My HTML-to-text pass dropped section numbers, so clauses are cited by heading. The licence itself cross-refers to "Section 2.1" for the Conditions for Use clause.

**1. Train or distil from outputs?** The text does not restrict it.
- "'Derivative Model' means all (a) modifications to the Model, (b) works based on the Model, and (c) any other derivative works of the Model. An output is not a Derivative Model."
- "NVIDIA claims no ownership rights in outputs. You are responsible for outputs and their subsequent uses."
- Preamble: "NVIDIA does not claim ownership to any outputs generated using the Models or Derivative Models."
- Only for **NVIDIA Cosmos Models** is training on outputs addressed: attribution "Built on NVIDIA Cosmos" applies if you "use a NVIDIA Cosmos Model or its outputs to create, train, fine tune, or otherwise improve an AI model". That is an attribution duty, not a prohibition, and it names only Cosmos.
- Text-level distillation: nothing in the text prevents it.
- Logit-level distillation: the text is silent. Whether a student trained on the teacher's logits is a "work based on the Model" is not answered by the text. LAWYER.
- Some Nemotron cards layer a second licence: the `Llama-3_1-Nemotron-Ultra-253B-v1` card reads "Your use of this model is governed by the NVIDIA Open Model License. Additional Information: Llama 3.1 Community License Agreement. Built with Llama." For those, the Llama terms apply too (see the earlier review's Llama row). The `NVIDIA-Nemotron-Nano-9B-v2` card names only the NVIDIA licence.

**2. Commercial use?** Yes, stated: "Models are commercially usable. You are free to create and distribute Derivative Models." The grant is a "perpetual, worldwide, non-exclusive, no-charge, royalty-free, revocable (as stated in Section 2.1) license".

**3. Field-of-use.** Section "AI Ethics": "Use of the Models under the Agreement must be consistent with NVIDIA's Trustworthy AI terms". Those terms (Last Modified June 27, 2024) say: "NVIDIA expressly prohibits the use of its products or services for any purpose in violation of applicable law or regulation, including but not limited to (a) illegal surveillance, (b) illegal collection or processing of biometric information ... or (c) illegal harassment, abuse, threatening or bullying of individuals or groups of individuals or intentionally misleading or deceiving others." No finance or trading restriction. The licence also says a model may be flagged a "Special-Purpose Model" in its documentation, one "only competent in a narrow set of purpose-specific tasks and should not be used for unintended or general-purpose applications". Per-model documentation was not read.

**4. Derived models.** "You are and will be the owner of Your Derivative Models" and you "may provide additional or different license terms" for them, provided your use otherwise complies. If you distribute the Model itself, you must give recipients a copy of the Agreement and include a Notice file: "Licensed by NVIDIA Corporation under the NVIDIA Open Model License". No requirement that a Derivative Model carry the same licence or a name. Cosmos attribution as above.

**5. Thresholds.** None found.

**6. Unilateral change or termination.** Yes, several:
- "NVIDIA may update this Agreement to comply with legal and regulatory requirements at any time and You agree to either comply with any updated license or cease Your copying, use, and distribution of the Model and any Derivative Model."
- The grant is "revocable (as stated in Section 2.1)" and "explicitly conditioned on Your full compliance".
- "If You bypass, disable, reduce the efficacy of, or circumvent any technical limitation, safety guardrail or associated safety guardrail hyperparameter ... without a substantially similar Guardrail appropriate for your use case, your rights under this Agreement will automatically terminate." Fine-tuning that weakens refusals could trigger it.
- Litigation termination: licences end if You sue alleging the Model infringes.
- Indemnity: "You will indemnify and hold harmless NVIDIA from and against any claim by any third party arising out of or related to your use or distribution of the Model, Derivative Models or outputs."

**Verdict as teacher: YES for text-level, with conditions; NEEDS LAWYER for logit-level and for the update and revocation clause.** Confirm per model card that no second licence (Llama) layers on, and that the model is not a Cosmos or Special-Purpose Model. Licence-text risk is the lowest of the four, with a revocation and update clause that the student does not escape if it counts as a Derivative Model.

## 4. Falcon (TII)

> Note: Falcon section numbers (Sections 3, 4, 5.x, 6, 9 and similar) in this section and elsewhere in this file are approximate: inferred from the licence's cross-references, not read from numbered headings.

The one page at `falcon-terms-and-conditions.html` carries four licences. Which applies depends on the model:

| Licence on the page | Models | Notable clauses |
|---|---|---|
| Falcon 2 11B TII License v1.0 | Falcon 2 11B | Same structure as the others, AUP flow-down. |
| Falcon 180B TII License v1.0 (September 2023) | Falcon-180B | Adds a Hosting Use ban (below). |
| Falcon Mamba 7B TII License v1.0 | Falcon Mamba | AUP flow-down; no hosting ban. |
| "Falcon 3 TII Falcon License", dated "December 2024", Sections 1 to 11 (section number approximate: inferred from the licence's cross-references, not read from numbered headings) | Falcon3, and Falcon-H1 per its card | AUP flow-down, attribution statement. |

The `Falcon3-7B-Instruct` card says "License: TII Falcon-LLM License 2.0" and links this page. The `Falcon-H1-7B-Instruct` card says "License: Falcon-LLM License" and links the same page. **The page text does not use the label "2.0".** The earlier review's "TII Falcon License 2.0" name is the card's wording; the text I read is the December 2024 licence. Whether Falcon-H1 is identical is inferred from the shared link only.

### 4a. Falcon3 / Falcon-H1 ("Falcon 3 TII Falcon License", December 2024)

**1. Train or distil from outputs?** Allowed, but with an output-use clause. Section 5.2 (section number approximate: inferred from the licence's cross-references, not read from numbered headings): "You may not use the Work or any Derivative Work or any output from the Work or Derivative Work, whether directly or indirectly, to create other works for any purpose which conflicts with the Acceptable Use Policy." Training a model on teacher outputs is "creating another work", so the AUP binds the student. The licence has no separate rule on logits versus text; the clause covers both ("directly or indirectly"). It also says nothing on whether the student is a "Derivative Work". Its definition is "any work ... that is based on (or derived from) the Work ... for which the editorial revisions, annotations, elaborations, or other modifications represent, as a whole, an original work of authorship", and "Object form" expressly includes "a trained and/or fine-tuned machine learning model". LAWYER.

**2. Commercial use?** The licence has no non-commercial clause. "Your copyright license to use the Work shall be royalty free and without charge." The grant is a "perpetual, worldwide, non-exclusive, irrevocable copyright license".

**3. Field-of-use.** Section 5.1 (section number approximate: inferred from the licence's cross-references, not read from numbered headings): "your use of the Work or any Derivative Work must comply with the Acceptable Use Policy at all times." The AUP I fetched (`acceptable-use-policy.html`, headed Falcon 180B v1.0, September 2023) reads in full: "You agree not to use Falcon 180B or any Work or Derivative Work ...: 1. In any way that violates any applicable national, federal, state, local or international law or regulation; 2. For the purpose of exploiting, harming or attempting to exploit or harm minors and/or living beings in any way; 3. To generate or disseminate verifiably false information with the purpose of harming others; and/or 4. To defame, disparage or otherwise harass others." No financial or trading restriction. The Falcon3 licence defines the AUP as "the latest version from time to time of the policy designated as such hosted at FalconLLM.tii.ae", and the AUP page I read names only Falcon 180B. LAWYER: confirm that this is the AUP for Falcon3.

**4. Derived models.** Section 4 (section number approximate: inferred from the licence's cross-references, not read from numbered headings): AUP restrictions "must be included as enforceable provisions by You in any type of legal agreement (e.g. a license) governing the use and/or distribution of the Work or any Derivative Works that You distribute"; give recipients a copy of the licence; modified-file notices; NOTICE file retention. You may add your own terms for your modifications, "provided Your use, reproduction, and distribution of the Work otherwise complies". Section 6 (section number approximate: inferred from the licence's cross-references, not read from numbered headings) (Publication): "You shall include prominently in any public statement regarding a Derivative Work the following statement: '[name of relevant Derivative Work] is built using artificial intelligence technology from the Technology Innovation Institute'." (The Falcon 2/180B/Mamba licences say "built using Falcon LLM technology".) You may request an adjusted statement. No naming prefix required.

**5. Thresholds.** None found in the Falcon3 text (a text search for "revenue" found only the unrelated app terms on the same page).

**6. Unilateral change.** Yes. Section 5.3 (section number approximate: inferred from the licence's cross-references, not read from numbered headings): "The Acceptable Use Policy may be updated from time to time. You should monitor the web address at which the Acceptable Use Policy is hosted to ensure that your use ... complies with the updated Acceptable Use Policy." Because Section 5.1 (section number approximate: inferred from the licence's cross-references, not read from numbered headings) requires compliance "at all times", TII can change the field of use at will. Termination: the licence text I read has no explicit termination clause other than the patent-litigation termination in Section 3 (section number approximate: inferred from the licence's cross-references, not read from numbered headings) ("any patent licenses granted to You ... shall terminate"). The copyright grant is "irrevocable". I did not find a termination-for-breach clause. The page also contains separate app terms ("Suspension and Termination") that concern the TII app, not the model licence.

### 4b. Falcon 180B TII License v1.0 (September 2023)

- Section 9 (section number approximate: inferred from the licence's cross-references, not read from numbered headings) Hosting Use: "'Hosting Use' means any use of the Work or a Derivative Work to offer shared instances or managed services based on the Work, any Derivative Work (including fine-tuned versions of a Work or Derivative Work) to third party users in an inference or finetuning API form." Then: "Subject to Section 9.4 (section number approximate: inferred from the licence's cross-references, not read from numbered headings), you are not licensed to use the Work or Derivative Work under this license for Hosting Use." Permission must be applied for at the Hosting Application Address, and a Hosting User is "subject to the separate license granted by TII".
- Excluded: "The use of the Work or Derivative Works to provide applications and integrated end user products which use the Work or Derivative Work in the background shall not be considered Hosting Use."
- Same output clause (5.2) (section number approximate: inferred from the licence's cross-references, not read from numbered headings), AUP updatability (5.3) and flow-down as above.
- The introductory note says: "Use of Falcon180B for hosted services may require a separate license."
- Falcon 180B is the gated model the earlier review could not read; it now reads as above.

**Verdict as teacher: NEEDS LAWYER (lean YES for Falcon3/H1 text-level).** The licence is permissive on commercial use and has no finance restriction, but (a) outputs cannot be used to create works that conflict with an AUP that TII may change unilaterally, (b) the AUP page I could read is the Falcon 180B one, and (c) the licence is labelled "2.0" on cards and undated-version on the page. Falcon 180B additionally bans Hosting Use without permission, so it is not a sensible teacher even if the owner-only platform is not hosting.

## 5. Summary

| Licence | Teacher for distillation | One-line reason |
|---|---|---|
| Gemma 1/2/3 (Terms of Use, Apr 1 2026) | **NEEDS LAWYER (lean NO)** | Student is a "Model Derivative" by definition ("distillation methods that use intermediate data representations or ... synthetic data Outputs"); it inherits the Prohibited Use Policy, which lists "automated decisions in ... finance" and "unlicensed ... financial professional practices". |
| Gemma 4 | **YES** | Plain Apache License 2.0 text read at `ai.google.dev/gemma/apache_2`. |
| Codestral 22B (MNPL-0.1) | **NO** | "only ... testing, research, Personal, or evaluation purposes in Non-Production Environments"; no commercial or hosted use. |
| NVIDIA Nemotron (NVIDIA Open Model License) | **YES, with conditions (LAWYER on logit-level, revocation and update clauses)** | "Models are commercially usable"; "An output is not a Derivative Model"; but "revocable" grant, unilateral update, guardrail-circumvention termination, and some cards add the Llama licence. |
| Falcon3 / H1 (TII Falcon License) | **NEEDS LAWYER (lean YES text-level)** | Outputs cannot create works conflicting with an AUP TII can update; no finance restriction in the AUP read. |
| Falcon-180B | **NO** (practical) | Hosting Use ban plus the same AUP and output clause. |

## 6. Where this contradicts or updates the earlier review

1. **Gemma 4:** the earlier row said "NEEDS OWNER REVIEW until the linked licence page is read: ... `ai.google.dev` could not be reached". Now read: it is plain Apache-2.0, and the Gemma Terms page itself carves Gemma 4 out. Can move toward ALLOWED under directive 63.3 once the per-repo LICENSE file at the pinned revision is checked.
2. **Gemma 1/2/3:** the earlier review recorded all three uses as UNREADABLE and left (c) open. The text now shows (c) is permitted but the student is a defined "Model Derivative" and inherits the Gemma Terms and Prohibited Use Policy. This is a stronger restriction than "distillation is allowed".
3. **OLMo-2 Instruct:** the earlier review flagged it only because the card added the Gemma Terms (unread). Those terms are now read and include the Model Derivative and distillation language above. Whether the Gemma Terms reach OLMo-2 Instruct depends on how its fine-tuning data was generated, which I did not examine. Keep NEEDS OWNER REVIEW.
4. **Codestral:** the earlier "NEEDS OWNER REVIEW (text not read)" becomes **BLOCKED** under directive 63.3 ("Non-commercial models: never"). The licence is explicitly a non-production, non-commercial licence.
5. **Nemotron:** the earlier row left all uses blank. Now: commercial use, derivative models and outputs are expressly permitted, but the grant is revocable and updatable. Some Nemotron cards also impose the Llama licence.
6. **Falcon3 / Falcon-H1:** the earlier name "TII Falcon License 2.0" is the card's wording; the page text is the December 2024 licence without a "2.0" label. Falcon-H1's card says only "Falcon-LLM License". **Falcon-180B:** now read; the Hosting Use restriction was not mentioned in the earlier review.
7. **Falcon-7B (Apache-2.0)** was marked ALLOWED from card text. That is unaffected, but the Falcon page shows TII uses several different licences; the per-repo check matters.

## 7. Clauses I could not read, or only partly read

- Gemma Terms archive (`https://gemma.ai/resources/terms-archive/`): not fetched. The version in force when a given Gemma model was downloaded is unknown.
- NVIDIA per-model documentation for "Special-Purpose Model" flags: not read.
- NVIDIA licence section numbers: stripped by my HTML conversion; cited by heading.
- Falcon AUP: only the Falcon 180B version was readable. No Falcon3-specific AUP was found.
- Falcon-H1's licence text itself was not separately read (card link only); the Falcon page was not checked for a H1-specific licence.
- Mistral's other model licences (Codestral Mamba, Codestral 25.xx) were not examined.
- HF raw LICENSE files were not fetched for Gemma (HF returned 403) or Falcon-H1 (404).
- Several fetches needed Firecrawl because the session proxy blocks `ai.google.dev` and HF raw for Gemma.

## 8. Items for a lawyer

1. Gemma Prohibited Use Policy 3.4 ("automated decisions ... finance") against an owner-only own-account trading system, and whether private, non-distributed use is "Distribution" at all (Section 3.1 flow-down).
2. Whether `gemma.ai/resources/...` is the authoritative host for the Gemma Terms.
3. NVIDIA: whether a student trained on teacher logits is a "work based on the Model", and the effect of the revocable grant and the unilateral update clause on a trained student.
4. Falcon: which AUP binds Falcon3 and Falcon-H1, and the effect of TII's right to change it.
5. Whether a model that "creates other works" under Falcon Section 5.2 (section number approximate: inferred from the licence's cross-references, not read from numbered headings) includes a distilled student.

## 9. Owner questions

Five questions for a qualified lawyer. Recommendation for each: **ask a lawyer before any use.**

1. **Gemma Prohibited Use Policy vs owner-only own-account trading.** Does PUP item 3.4 ("automated decisions ... finance") or 2.2/3.6 reach a private system trading the owner's own funds? Recommendation: ask a lawyer before any use.
2. **Does private use count as Distribution?** Gemma Section 3.1 duties (flow-down, Agreement copy, Notice file) attach on Distribution. Does owner-only internal use trigger them? Recommendation: ask a lawyer before any use.
3. **Gemma host authority.** Is `gemma.ai/resources/...` (the host Firecrawl returned for `ai.google.dev`) the authoritative host for the Gemma Terms, PUP and Gemma 4 licence? Recommendation: ask a lawyer before any use.
4. **NVIDIA Open Model License.** Is logit-level distillation a "work based on the Model"; what are the effects of the revocable grant, the unilateral update clause and guardrail-circumvention termination on a trained student? Recommendation: ask a lawyer before any use.
5. **Which AUP binds Falcon3.** The AUP page read is headed Falcon 180B v1.0; the Falcon3 licence points at "the latest version" hosted at FalconLLM.tii.ae, which TII may change. Recommendation: ask a lawyer before any use.
