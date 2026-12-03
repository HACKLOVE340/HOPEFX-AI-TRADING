# Open-weight model licence review, 2026-12-03

> **This is a technical reading of licence text, not legal advice.** It records what
> the licence files say, quoted, with the source URL and the date each was read. It does
> **not** override any owner directive and it **authorises no use**: no download, no
> rented-GPU run, no fine-tune and no distillation happens because of this document.
> Each of those still needs the owner's decision (directive 63, items 3 and 7).

> See also `docs/ai/research/MODEL_LICENCE_REVIEW_ADDENDUM_2026-12-03.md`: it reads the four licences this review could not. Codestral is now BLOCKED under directive 63.3 (non-commercial, never); Gemma 4 is a candidate pending a LICENSE check at the pinned revision.

**Question asked.** Which open-weight model families may the owner (a) run locally and on
rented GPUs for a private, owner-only trading-analysis platform, (b) fine-tune, and (c) use
as a *teacher* whose outputs train the owner's own smaller models (distillation)?

**The rule applied.** The task calls it "directive 354". No directive has that number:
it is **line 354** of `docs/ai/OWNER_DIRECTIVES.md`, which sits inside **directive 63,
item 3** ("Licence before download", owner, 2026-11-30). It says, verbatim:

- "Read the LICENSE file or card text, not just the Hub tag."
- "Apache, MIT, BSD and CC-BY are allowed."
- "Custom licences (Llama, Gemma, OpenRAIL, NVIDIA Open, LFM) go to the owner, case by case."
- "Non-commercial models: never. Non-commercial eval sets: internal scoring only, after a licence check."
- "A derived dataset inherits its parent's terms."

Applied mechanically, that gives three classes:

| Class | Meaning here |
|---|---|
| **ALLOWED** | The licence file or card text was read and is Apache-2.0 or MIT (BSD and CC-BY would also qualify). |
| **NEEDS OWNER REVIEW** | A custom licence, or licence text that could not be read. Text that was not read is never ALLOWED. |
| **BLOCKED** | The text read is non-commercial or research-only, or it prohibits the use asked about. |

Other directives this review applies:

- **Directive 63.2.** Every source is labelled: *read-at-source* (the publisher's own repo or file), *secondary*, or *unverified*.
- **Directive 63.7.** Rented GPUs, HF Jobs, Spaces and endpoints need the owner's approval for each run, whatever the licence says. Column (a) below answers only "does the licence permit running it", not "may we rent a GPU".
- **Directive 63.8.** Artifacts are pinned and fetched, never committed. This review downloaded **no weights**: only LICENSE, USE_POLICY and README text, plus Hub API metadata.
- **Directive 63.3, last bullet.** A dataset made of a teacher's outputs is a derived dataset, so it inherits the teacher's terms. That makes column (c) depend on the teacher's licence even where the licence text itself is silent about outputs.
- **Directive 37** (licensing is not waived) and **directive 19** (licensed assets) are not touched.

**Premise taken from the task, not verified.** The task describes the platform as
"private, owner-only". The repository also contains billing and subscription code, so
whether the platform's use is "commercial" in a given licence's sense is a question this
review does **not** answer. Directive 63.3 makes the answer unnecessary for
classification: non-commercial licences are BLOCKED whatever the answer, and custom
licences go to the owner whatever the answer.

All sources below were retrieved on **2026-12-03** through the session proxy. Hub commit
shas are given for the repos whose files are quoted, so a later reader can check the
same revision.

---

## 1. Summary table

The column headings mean: (a) run it; (b) fine-tune it; (c) use its outputs to train
another model. The (a), (b) and (c) cells state what the **licence text** says. The
classification column applies directive 63.3.

| Family / repos | (a) run | (b) fine-tune | (c) distil-from | Classification | Confidence |
|---|---|---|---|---|---|
| **Qwen3 / Qwen3.5 / Qwen3.6 / Qwen3-Coder / Qwen3Guard** (Apache-2.0 repos) | Yes | Yes | Yes. No output restriction in Apache-2.0. | **ALLOWED** for each repo whose LICENSE file is Apache-2.0 | High for the two files read (Qwen3-8B, Qwen3-235B-A22B-Instruct-2507). Medium for the other ~189 repos, which are tag-only. |
| **Qwen3.8-Flash-Next** (Qwen Community License 1.0) | Yes, with conditions | Yes ("fine-tune" is granted) | Not restricted by the text | **NEEDS OWNER REVIEW** (custom) | High (text read) |
| **Qwen3.8-2.4T-A95B / "Max"** (Qwen3.8-Max License) | Yes, with conditions | Yes | Not restricted by the text | **NEEDS OWNER REVIEW** (custom) | High (text read) |
| **Qwen3-Omni-30B-A3B** | ? | ? | ? | **NEEDS OWNER REVIEW** (UNVERIFIED: no LICENSE file in the repo; the card YAML says `license: other`, `license_name: apache-2.0`) | Low |
| **Qwen2.5 0.5B/1.5B/7B/14B/32B** and other Apache-2.0 Qwen2.5 repos (73 repos) | Yes | Yes | Yes | **ALLOWED** for each repo whose LICENSE file is Apache-2.0 | High for 7B (file read). Medium for the rest. |
| **Qwen2.5-72B family** (Qwen LICENSE AGREEMENT, 2024-09-19; 14 repos incl. VL-72B, Math-72B) | Yes (a licence is needed above 100M MAU) | Yes | Allowed. "Built with Qwen" / "Improved using Qwen" is required if the model is distributed or made available. | **NEEDS OWNER REVIEW** (custom) | High |
| **Qwen2.5-3B family** (Qwen RESEARCH LICENSE; 15 repos incl. Coder-3B, VL-3B, Omni-3B) | Non-commercial only | Non-commercial only | Non-commercial only | **BLOCKED** (non-commercial) | High |
| **Qwen2-72B-Instruct** (Tongyi Qianwen LICENSE, 2023-08-03) | Yes (a licence is needed above 100M MAU) | Yes | **Prohibited**: "can not use … any output therefrom to improve any other large language model" | **NEEDS OWNER REVIEW** for (a)/(b); **BLOCKED** for (c) | High |
| **Llama 3.1 / 3.2 / 3.3** (Llama Community License + Acceptable Use Policy) | Yes (a licence is needed above 700M MAU) | Yes | Allowed. A model that is distributed or made available must start its name with "Llama". | **NEEDS OWNER REVIEW** (custom, named in 63.3) | High (read on Meta's GitHub; the HF gated prompt matches) |
| **Gemma 1 / 2 / 3** (Gemma Terms of Use) | UNREADABLE | UNREADABLE | UNREADABLE | **NEEDS OWNER REVIEW** (custom, named in 63.3; text not read) | None |
| **Gemma 4** (card says Apache 2.0) | Card says Apache 2.0 | Card says Apache 2.0 | Card says Apache 2.0 | **NEEDS OWNER REVIEW** until the linked licence page is read: no LICENSE file in the repo, and `ai.google.dev` could not be reached | Low-medium |
| **DeepSeek-V3** (original repo, DeepSeek License v1.0 for the weights) | Yes, with use restrictions | Yes | Allowed, but a distilled student is a "Derivative" and inherits Attachment A | **NEEDS OWNER REVIEW** (custom; one clause touches automated trading) | High |
| **DeepSeek-V3-0324, V3.1, R1, R1-0528** (MIT) | Yes | Yes | Yes. The R1 card names distillation explicitly. | **ALLOWED** | High |
| **DeepSeek-R1-Distill-Qwen** (1.5B/7B/14B/32B) | Yes | Yes | Yes | **ALLOWED** (MIT file; the card says the Qwen-2.5 base is Apache 2.0) | High |
| **DeepSeek-R1-Distill-Llama** (8B, 70B) | Llama terms | Llama terms | Llama terms | **NEEDS OWNER REVIEW** (the file says MIT, but the card says it derives from Llama 3.1 / 3.3 under the Llama licence) | High |
| **Mistral Small 24B 2501 / Small 3.1 2503 / Nemo 2407** (Apache 2.0 per card text) | Yes | Yes | Yes | **ALLOWED** | Medium (card text only; no LICENSE file in the repos) |
| **Mistral 7B v0.3, Mixtral 8x7B** | Tag says Apache | Tag says Apache | Tag says Apache | **NEEDS OWNER REVIEW** (UNVERIFIED: tag only, no licence prose and no LICENSE file) | Low |
| **Mistral Large 2411, Ministral 8B 2410** (Mistral AI Research License, MRL-0.1) | Research Purposes only | Research Purposes only | Research Purposes only (Outputs included) | **BLOCKED** (non-commercial) | High (text read from the HF card) |
| **Codestral 22B v0.1** (MNPL-0.1) | UNREADABLE | UNREADABLE | UNREADABLE | **NEEDS OWNER REVIEW** (text not read) | None |
| **Phi-4, Phi-4-mini, Phi-4-reasoning** (MIT) | Yes | Yes | Yes | **ALLOWED** | High (phi-4 read; the other two are tag + licence link) |
| **OLMo-2 base** (Apache 2.0) | Yes | Yes | Yes | **ALLOWED** | High (card text) |
| **OLMo-2 Instruct** (7B, 32B) | Apache, plus the Gemma Terms on its fine-tune data | same | same | **NEEDS OWNER REVIEW** (the card adds the Gemma Terms of Use, which were UNREADABLE) | Medium |
| **Falcon-7B / -7B-Instruct** (Apache 2.0) | Yes | Yes | Yes | **ALLOWED** | High (card text) |
| **Falcon-180B** (Falcon-180B TII License + AUP) | UNREADABLE | UNREADABLE | UNREADABLE | **NEEDS OWNER REVIEW** (gated; text not read) | None |
| **Falcon3, Falcon-H1** (TII Falcon License 2.0) | UNREADABLE | UNREADABLE | UNREADABLE | **NEEDS OWNER REVIEW** (custom; text not read) | None |
| **Yi-1.5, Yi-34B-Chat** (Apache 2.0 at the current revision) | Yes | Yes | Yes. 01.AI asks for an attribution line in derivative works. | **ALLOWED** at the current revision. Pin the revision: older Yi releases used a community licence. | High |
| **gpt-oss-20b / 120b** (Apache 2.0 + a one-line usage policy) | Yes | Yes | Yes | **ALLOWED** | High |
| **IBM Granite 3.3** (Apache 2.0, card text) | Yes | Yes | Yes | **ALLOWED** | Medium (card text) |
| **SmolLM3-3B** (Apache 2.0, card text) | Yes | Yes | Yes | **ALLOWED** | Medium (card text) |
| **NVIDIA Nemotron** (NVIDIA Open Model License) | UNREADABLE | UNREADABLE | UNREADABLE | **NEEDS OWNER REVIEW** (custom, named in 63.3; text not read) | None |
| **Liquid LFM2** (LFM Open License v1.0) | Yes below US$10M annual revenue | same | Not restricted by the text | **NEEDS OWNER REVIEW** (custom, named in 63.3) | High (text read) |

**Why these extra families were added:**

- **gpt-oss.** A large, permissively licensed teacher. That is the property that matters most for (c).
- **Granite** and **SmolLM3.** Permissively licensed candidates for the small *student* side of (c).
- **Nemotron** and **LFM2.** Widely used, and directive 63.3 names their licences (NVIDIA Open, LFM) as owner-review cases, so the owner needs the facts.
- **Qwen3.8** and **Gemma 4.** These turned up during the per-repo check of the Qwen3 and Gemma namespaces. They do not carry the licence the family name would suggest.

### Lists by class

**BLOCKED:**

- Qwen2.5-3B family (Qwen RESEARCH LICENSE): all three uses.
- Mistral Large 2411 and Ministral 8B 2410 (MRL-0.1): all three uses.
- Qwen2-72B-Instruct (Tongyi Qianwen licence): use (c) only.

**NEEDS OWNER REVIEW:**

- Custom licences, text read:
  - Qwen3.8 Flash-Next
  - Qwen3.8 Max
  - Qwen2.5-72B family
  - Qwen2-72B, for (a) and (b)
  - Llama 3.1, 3.2 and 3.3
  - DeepSeek-V3 (original repo)
  - DeepSeek-R1-Distill-Llama
  - LFM2
- Text not read:
  - Gemma 1, 2 and 3
  - Gemma 4
  - Codestral
  - Falcon-180B
  - Falcon3 and Falcon-H1
  - Nemotron
  - OLMo-2 Instruct (Gemma Terms)
- Tag only, unverified:
  - Qwen3-Omni
  - Mistral 7B v0.3
  - Mixtral 8x7B

**ALLOWED** (only for the exact repo whose file or card text was read, at the pinned revision):

- Qwen3 Apache repos
- Qwen2.5 Apache repos
- DeepSeek-V3-0324, V3.1, R1 and R1-0528
- DeepSeek-R1-Distill-Qwen
- Mistral Small 2501, Small 3.1 and Nemo
- Phi-4
- OLMo-2 base
- Falcon-7B
- Yi-1.5 and Yi-34B (current revision)
- gpt-oss
- Granite 3.3
- SmolLM3

ALLOWED means only that the licence class passes directive 63.3. Directives 63.4 to 63.8 still apply before anything is run.

---

## 2. UNREADABLE sources, and what the owner must do to read them

No content is stated for any of these. Nothing about them was filled in from memory.

| Licence | Where it lives | Why it was not read | What the owner must do |
|---|---|---|---|
| Gemma Terms of Use (Gemma 1/2/3) and the Gemma Prohibited Use Policy | `https://ai.google.dev/gemma/terms`, `https://ai.google.dev/gemma/prohibited_use_policy`; HF repos `google/gemma-*` are gated (`gated: manual`) | The proxy refused `ai.google.dev` (curl code 000). HF raw files returned 401, and the HF gated prompt contains only "please ensure you're logged in … and click below". | Open both URLs in a browser, save the text with the date and a sha256, or accept the gate on HF with the owner's account and read the card. Then classify. |
| Gemma 4 licence page | `https://ai.google.dev/gemma/docs/gemma_4_license` (linked from `google/gemma-4-*` cards) | Same proxy refusal. The repos have no LICENSE file; the card says "License: Apache 2.0". | Read the page. If it is the plain Apache-2.0 text with no added terms, Gemma 4 moves to ALLOWED. |
| Mistral Non-Production License MNPL-0.1 (Codestral 22B) | `https://mistral.ai/licences/MNPL-0.1.md` | The proxy refused `mistral.ai`. Unlike MRL, the text is not embedded in the HF card. | Read the URL and record its hash. |
| Falcon-180B TII License + Acceptable Use Policy | `https://huggingface.co/spaces/tiiuae/falcon-180b-license/blob/main/LICENSE.txt` and `…/ACCEPTABLE_USE_POLICY.txt` | The Space returned 401 without a login. The model repo files are gated (`gated: auto`). | Log in to HF with the owner's account and read both files. |
| TII Falcon License 2.0 (Falcon3, Falcon-H1) | `https://falconllm.tii.ae/falcon-terms-and-conditions.html` | The proxy refused the host. | Read the URL in a browser. |
| NVIDIA Open Model License (Nemotron) | `https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/` | The proxy refused the host. The card says only "ready for commercial use" and "Governing Terms: … NVIDIA Open Model License Agreement". | Read the URL in a browser. |

If the owner wants an agent to read these, the session needs these hosts added to its
network allowlist through the normal approval prompt: `ai.google.dev`, `mistral.ai`,
`falconllm.tii.ae` and `www.nvidia.com`. This review did not work around the proxy
refusals (directive 63.10).

---

## 3. Per-family evidence

Quotes are verbatim and short. "Read-at-source" means the publisher's own repository file.

### 3.1 Qwen

**Qwen3 / Qwen3.5 / Qwen3.6 / Qwen3-Coder: Apache License 2.0.** Read-at-source.

- `https://huggingface.co/Qwen/Qwen3-8B/raw/main/LICENSE` (commit `b968826d9c46`, sha256 prefix `832dd9e00a68dd83`)
- `https://huggingface.co/Qwen/Qwen3-235B-A22B-Instruct-2507/raw/main/LICENSE` (commit `ac9c66cc9b46`); byte-identical to Qwen3-8B's file

Both files are the standard Apache-2.0 text ("Apache License / Version 2.0, January 2004"),
closing with "Copyright 2024 Alibaba Cloud".

- **Commercial use:** yes. Section 2 grants a "perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable copyright license".
- **Outputs:** Apache-2.0 contains no clause restricting the use of outputs.
- **Redistribution (section 4):** "(a) You must give any other recipients of the Work or Derivative Works a copy of this License; and (b) You must cause any modified files to carry prominent notices stating that You changed the files".
- **Naming:** section 6 grants no trademark rights, so a derivative should not use "Qwen" as a brand.
- **Thresholds:** none. **Acceptable-use policy:** none in the file. **Gating:** not gated.
- **Coverage:** a Hub API listing of `author=Qwen&search=Qwen3` returned 212 repos, 191 tagged `apache-2.0`. Only the two files above were read. Directive 63.3 requires the exact repo's LICENSE file to be read before each download.

**Qwen3.8-Flash-Next: "Qwen Community License 1.0".** Read-at-source:
`https://huggingface.co/Qwen/Qwen3.8-Flash-Next/raw/main/LICENSE` (commit `812d96e10a0d`).
It is an MIT-style grant with two conditions.

- **Grant:** "to use, copy, modify, merge, publish, distribute, sublicense, sell, deploy, host, fine-tune, and create derivative works".
- **Display threshold:** "If the Software (or any derivative works thereof) is Used for any of the licensee's commercial products or services that have more than 100,000,000 monthly active users or US$ 20,000,000 (or equivalent in other currencies) monthly revenue, respective model name must be prominently displayed on the user interface".
- **Separate licence:** one is needed for a "Model as a Service or AI Work Assistant business".
- **Internal-use carve-out:** "The foregoing requirement shall not apply to the licensee's internal Use of the Software, provided that such Use does not make the Software, its outputs, or its underlying model capabilities available to any third party."
- **Outputs:** no clause restricts using outputs to train other models.
- **Gating:** not gated.

**Qwen3.8-2.4T-A95B: "Qwen3.8-Max License".** Read-at-source:
`https://huggingface.co/Qwen/Qwen3.8-2.4T-A95B/raw/main/LICENSE` (commit `4f885e51d6bb`).
It is identical in structure to the Community License. The one difference is that the
separate-licence condition applies only where aggregate revenue "exceeds US$50,000,000 …
during any consecutive twelve (12) months".

**Qwen3-Omni-30B-A3B.** UNVERIFIED. The repo has no LICENSE file (404 at
`…/Qwen3-Omni-30B-A3B-Instruct/raw/main/LICENSE`). The card YAML reads `license: other`,
`license_name: apache-2.0`, and no licence prose was found.

**Qwen2.5 Apache repos.** Read-at-source:
`https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/raw/main/LICENSE` (commit `a09a35458c70`) is
byte-identical to the Qwen3-8B Apache file. The Hub listing shows 73 Qwen2.5 repos tagged
`apache-2.0`.

**Qwen2.5-72B family: "Qwen LICENSE AGREEMENT", released 2024-09-19.** Read-at-source:
`https://huggingface.co/Qwen/Qwen2.5-72B-Instruct/raw/main/LICENSE` (commit `495f39366efe`).

- **Grant:** "to use, reproduce, distribute, copy, create derivative works of, and make modifications to the Materials".
- **Threshold:** "If you are commercially using the Materials, and your product or service has more than 100 million monthly active users, you shall request a license from us."
- **Outputs and distillation (5b):** "If you use the Materials or any outputs or results therefrom to create, train, fine-tune, or improve an AI model that is distributed or made available, you shall prominently display “Built with Qwen” or “Improved using Qwen” in the related product documentation." The duty applies only when the model is "distributed or made available". This review does not decide whether an owner-only platform meets that trigger.
- **Redistribution (3c):** a Notice file containing "Qwen is licensed under the Qwen LICENSE AGREEMENT, Copyright (c) Alibaba Cloud. All Rights Reserved."
- **Governing law:** PRC law, courts of Hangzhou.
- **Same licence:** the Hub tags these 14 repos `qwen`: Qwen2.5-72B, -72B-Instruct and its quantisations, Math-72B, Math-72B-Instruct, the Math-PRM and RM models, and VL-72B.

**Qwen2.5-3B family: "Qwen RESEARCH LICENSE AGREEMENT", released 2024-09-19.** Read-at-source:
`https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/raw/main/LICENSE` (commit `aa8e72537993`).

- **Grant:** "FOR NON-COMMERCIAL PURPOSES ONLY".
- **Definition:** "'Non-Commercial' shall mean for research or evaluation purposes only."
- **Commercial use:** "If you are commercially using the Materials, you shall request a license from us."
- **Same licence:** the Hub tags these 15 repos `qwen-research`, including Qwen2.5-3B, Qwen2.5-Coder-3B, Qwen2.5-VL-3B and Qwen2.5-Omni-3B.
- **Classification:** BLOCKED under 63.3 ("Non-commercial models: never").

**Qwen2-72B-Instruct: "Tongyi Qianwen LICENSE AGREEMENT", released 2023-08-03.** Read-at-source:
`https://huggingface.co/Qwen/Qwen2-72B-Instruct/raw/main/LICENSE` (commit `c867f763ef53`).

- **Threshold:** the same 100M-MAU clause as Qwen2.5-72B.
- **Rule 5b:** "You can not use the Materials or any output therefrom to improve any other large language model (excluding Tongyi Qianwen or derivative works thereof)." Distillation into the owner's own model is prohibited by this text.

### 3.2 Llama 3.1 / 3.2 / 3.3: Llama Community License Agreement + Acceptable Use Policy

**Sources.** Read-at-source on Meta's GitHub, `meta-llama/llama-models` (HEAD `0e0b8c519242`):

- `https://raw.githubusercontent.com/meta-llama/llama-models/main/models/llama3_1/LICENSE` (release date July 23, 2024)
- `…/models/llama3_2/LICENSE` (September 25, 2024)
- `…/models/llama3_3/LICENSE` (December 6, 2024)
- `…/models/llama3_1/USE_POLICY.md`, `…/models/llama3_2/USE_POLICY.md` and `…/models/llama3_3/USE_POLICY.md`

**Cross-check.** The HF repos are gated (`gated: manual`), and their raw files return 401.
The HF API `cardData.extra_gated_prompt` for `meta-llama/Llama-3.1-8B-Instruct` (commit
`0e9e39f249a1`) carries the licence text, and the clauses quoted below appear in it verbatim.
Apart from version strings and markdown, the 3.1 and 3.3 licence texts are the same.

- **Commercial use:** yes, but "If, on the Llama 3.1 version release date, the monthly active users of the products or services made available by or for Licensee, or Licensee’s affiliates, is greater than 700 million monthly active users in the preceding calendar month, you must request a license from Meta".
- **Outputs and distillation (1.b.i):** "If you use the Llama Materials or any outputs or results of the Llama Materials to create, train, fine tune, or otherwise improve an AI model, which is distributed or made available, you shall also include “Llama” at the beginning of any such AI model name." Distribution also requires the user to "prominently display “Built with Llama”".
- **Trigger:** both duties apply only to a model or product that is "distributed or made available". This review does not decide whether that trigger applies.
- **Redistribution (1.b.iii):** a Notice file containing "Llama 3.1 is licensed under the Llama 3.1 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved."
- **The Acceptable Use Policy is incorporated (1.b.iv).**
- **Clauses that touch a trading platform** (3.1 and 3.2 policy):
  - Do not "Engage in the unauthorized or unlicensed practice of any profession including, but not limited to, financial, legal, medical/health, or related professional practices".
  - Do not "Intentionally deceive or mislead others", including "Generating, promoting, or furthering fraud".
  - Do not "Fail to appropriately disclose to end users any known dangers of your AI system".
- **Llama 3.2 multimodal (USE_POLICY line 43):** "With respect to any multimodal models included in Llama 3.2, the rights granted under Section 1(a) … are not being granted to you if you are an individual domiciled in, or a company with a principal place of business in, the European Union." The 3.2 text models (1B and 3B) are not multimodal.
- **Classification:** NEEDS OWNER REVIEW. Directive 63.3 names Llama.

### 3.3 Gemma

- **Gemma 1, 2 and 3:** UNREADABLE (see section 2). The Hub listing shows 95 `google/gemma*` repos tagged `gemma` and `gated: manual`, plus `gemma-7b-AWQ` and `gemma-2b-AWQ` tagged `gemma-terms-of-use`.
- **Gemma 4:** 38 repos (`google/gemma-4-*`) are tagged `apache-2.0` and not gated. The card for `google/gemma-4-31B-it` (commit `842da3794eaa`) says "License: Apache 2.0", linking to `https://ai.google.dev/gemma/docs/gemma_4_license`, which could not be read. The repo has no LICENSE file.
- **Gemma Scope:** 21 `google/gemma-scope*` repos (interpretability artifacts, not chat models) are tagged `cc-by-4.0`. That would be ALLOWED for the artifacts themselves once the file or card text is read, but they are not candidates for (a) to (c).

### 3.4 DeepSeek

**DeepSeek-V3, original repo: two licences.** Read-at-source:
`https://huggingface.co/deepseek-ai/DeepSeek-V3/raw/main/LICENSE-MODEL` (commit `e815299b0bcb`,
sha256 prefix `ccfee4895df06bca`). The repo has `LICENSE-CODE` (MIT) for the code and
"DEEPSEEK LICENSE AGREEMENT / Version 1.0, 23 October 2023" for the weights.

- **README section 7:** "The use of DeepSeek-V3 Base/Chat models is subject to the Model License. DeepSeek-V3 series (including Base and Chat) supports commercial use."
- **Distillation creates a Derivative:** "'Derivatives of the Model' means … any other model which is created or initialized by transfer of patterns of the weights, parameters, activations or output of the Model, to the other model, in order to cause the other model to perform similarly to the Model, including - but not limited to - distillation methods entailing the use of intermediate data representations or methods based on the generation of synthetic data by the Model for training the other model." A student distilled from V3 is therefore a Derivative, bound by paragraph 5 and Attachment A.
- **Outputs (paragraph 6):** "DeepSeek claims no rights in the Output You generate … No use of the output can contravene any provision as stated in the License."
- **Clauses that touch a trading platform** (Attachment A: "You agree not to use the Model or Derivatives of the Model"):
  - "For fully automated decision making that adversely impacts an individual’s legal rights or otherwise creates or modifies a binding, enforceable obligation". An order placed without a human in the loop may create a binding obligation. The owner should decide how this clause bears on any automated execution path. This review does not decide it.
  - "To generate or disseminate verifiably false information and/or content with the purpose of harming others".
- **Distribution (paragraph 4a):** the use-based restrictions "MUST be included as an enforceable provision" in any agreement governing use or distribution.
- **Further terms:** paragraph 7 says "DeepSeek reserves the right to restrict (remotely or otherwise) usage of the Model in violation of this License". Governing law is PRC law.
- **Classification:** NEEDS OWNER REVIEW (custom).

**DeepSeek-V3-0324, V3.1, R1, R1-0528: MIT.** Read-at-source:
`https://huggingface.co/deepseek-ai/DeepSeek-R1/raw/main/LICENSE` (commit `56d4cbbb4d29`)
reads "MIT License / Copyright (c) 2023 DeepSeek". The V3-0324 LICENSE is the same 1,064-byte
MIT file. V3.1 and R1-0528 are tagged `mit` with a LICENSE file; their files were not opened.

The R1 card (`…/DeepSeek-R1/raw/main/README.md`, section 7) says: "DeepSeek-R1 series support
commercial use, allow for any modifications and derivative works, including, but not limited
to, distillation for training other LLMs."

- **R1-Distill-Qwen** (1.5B/7B/14B/32B): the LICENSE file is MIT (read for 7B). The card says they are "derived from Qwen-2.5 series, which are originally licensed under Apache 2.0 License". Classification: ALLOWED.
- **R1-Distill-Llama** (8B and 70B): the LICENSE file is MIT, and the repo tag is `mit`. The card (byte-identical to R1's) says: "DeepSeek-R1-Distill-Llama-8B is derived from Llama3.1-8B-Base and is originally licensed under llama3.1 license" and "DeepSeek-R1-Distill-Llama-70B is derived from Llama3.3-70B-Instruct and is originally licensed under llama3.3 license". The Llama terms in section 3.2 therefore apply too, so the MIT tag alone cannot make these ALLOWED. Classification: NEEDS OWNER REVIEW.

### 3.5 Mistral

**Mistral AI Research License (MRL-0.1): Mistral-Large-Instruct-2411 and Ministral-8B-Instruct-2410.**
Read-at-source: the full text is embedded in the HF card's `extra_gated_prompt`.

- `https://huggingface.co/mistralai/Mistral-Large-Instruct-2411/raw/main/README.md` (commit `d1490ce9ce24`)
- `…/Ministral-8B-Instruct-2410/raw/main/README.md` (commit `2f494a194c5b`)

The canonical URL `https://mistral.ai/licenses/MRL-0.1.md` could not be reached.

- **Usage limitation (3.2):** "You shall only use the Mistral Models, Derivatives (whether or not created by Mistral AI) and Outputs for Research Purposes."
- **"Research Purposes":** "solely for (a) personal, scientific or academic research, and (b) for non-profit and non-commercial purposes, and not directly or indirectly connected to any commercial activities or business operations".
- **Derivatives:** fine-tuned versions are expressly Derivatives ("including but not limited to any customized or fine-tuned version thereof"). Outputs are bound too.
- **Classification:** BLOCKED for (a), (b) and (c) under 63.3.

**Apache 2.0 Mistral models.** No LICENSE files are in these repos.

| Repo | Commit | Evidence |
|---|---|---|
| `mistralai/Mistral-Small-24B-Instruct-2501` | `8f4e4ef338fc` | Card text: "**Apache 2.0 License:** Open license allowing usage and modification for both commercial and non-commercial purposes." |
| `mistralai/Mistral-Small-3.1-24B-Instruct-2503` | not recorded | Card text: the same sentence as Small 2501. |
| `mistralai/Mistral-Nemo-Instruct-2407` | `04d8a90549d2` | Card text: "Released under the **Apache 2 License**". |

All three are ALLOWED (medium confidence: card text, no licence file).

**Tag only.** `mistralai/Mistral-7B-Instruct-v0.3` and `mistralai/Mixtral-8x7B-Instruct-v0.1` show
`license: apache-2.0` in the YAML and no licence prose. They are UNVERIFIED under 63.3
("not just the Hub tag") and classed NEEDS OWNER REVIEW until card prose or a LICENSE file is read.

**Codestral-22B-v0.1.** UNREADABLE (MNPL-0.1; see section 2). The card says only that it
"is released under the `MNLP-0.1` license". Nothing about its content is stated here.

### 3.6 Phi-4: MIT

Read-at-source: `https://huggingface.co/microsoft/phi-4/raw/main/LICENSE` (commit `2db69c1c3e91`)
reads "Copyright (c) Microsoft Corporation. / MIT License". The model card's table says
"**License** | MIT".

- **Outputs and redistribution:** MIT imposes no output restriction. Redistribution keeps the copyright and permission notice.
- **Not a licence term, but relevant:** the card's responsible-AI section says "Developers should assess suitability of using models in high-risk scenarios where unfair, unreliable or offensive outputs might be extremely costly or lead to harm."
- **Phi-4-mini-instruct and Phi-4-reasoning:** tagged `mit`, with LICENSE links in the API metadata. Their files were not opened.

### 3.7 OLMo-2 (AI2)

**OLMo-2 base: Apache 2.0.** Read-at-source: `https://huggingface.co/allenai/OLMo-2-1124-7B/raw/main/README.md`
(commit `7df9a82518af`) reads "**License:** The code and model are released under Apache 2.0."
Classification: ALLOWED.

**OLMo-2 Instruct (7B and 32B): Apache 2.0, with an added note.**

- **Sources:** `https://huggingface.co/allenai/OLMo-2-1124-7B-Instruct/raw/main/README.md` (commit `470b1fba1ae0`) and `…/OLMo-2-0325-32B-Instruct/raw/main/README.md`.
- **Card text:** "OLMo 2 is licensed under the Apache 2.0 license. OLMo 2 is intended for research and educational use."
- **The added note:** "This model has been fine-tuned using a dataset mix with outputs generated from third party models and are subject to additional terms: Gemma Terms of Use."
- **Classification:** NEEDS OWNER REVIEW, because the Gemma Terms are UNREADABLE and directive 63.3 says a derived dataset inherits its parent's terms.

### 3.8 Falcon (TII)

- **Falcon-7B-Instruct: Apache 2.0.** Read-at-source: `https://huggingface.co/tiiuae/falcon-7b-instruct/raw/main/README.md` (commit `8782b5c5d8c9`) reads "Falcon-7B-Instruct is made available under the Apache 2.0 license." Classification: ALLOWED.
- **Falcon-180B:** UNREADABLE (see section 2). The gated prompt names the "Falcon-180B TII license" and an "acceptable use policy".
- **Falcon3-7B-Instruct and Falcon-H1:** UNREADABLE. The Falcon3 card (commit `1e57a0ecd176`) says "License: TII Falcon-LLM License 2.0" and links to `falconllm.tii.ae`, which could not be reached.

### 3.9 Yi (01.AI)

- **Yi-34B-Chat:** read-at-source, `https://huggingface.co/01-ai/Yi-34B-Chat/raw/main/LICENSE` (commit `cf02cb50f2a0`), standard Apache-2.0 text. The card says: "The code and weights of the Yi series models are distributed under the Apache 2.0 license, which means the Yi series models are free for personal usage, academic purposes, and commercial use."
- **Licence history:** the same card records that "The Yi Series Models Community License Agreement is updated to v2.1" (2023-11-23). Earlier revisions were under a different licence, so the revision downloaded must be pinned and its LICENSE file checked.
- **Yi-1.5-9B-Chat:** the NOTICE file (commit `1a0fc698cf88`) is Apache 2.0, with a requested attribution: "This work is a derivative of [The Yi-1.5 Series Model You Base On] by 01.AI, used under the Apache 2.0 License."
- **Classification:** ALLOWED at the current revisions.

### 3.10 Other families added (reason given in section 1)

- **gpt-oss-20b / 120b (OpenAI).** Read-at-source: `https://huggingface.co/openai/gpt-oss-20b/raw/main/LICENSE` (commit `6cee5e81ee83`), the standard Apache-2.0 body (byte-identical to the Qwen3 file in its first 170 lines). The card says "**Permissive Apache 2.0 license:** Build freely without copyleft restrictions or patent risk". `USAGE_POLICY` reads in full: "We aim for our tools to be used safely, responsibly, and democratically, while maximizing your control over how you use them. By using OpenAI gpt-oss-20b, you agree to comply with all applicable law." The 120b licence was taken from its tag and file listing only; its file was not opened. Classification: ALLOWED.
- **IBM Granite 3.3 8B Instruct.** Card text (commit `51dd4bc2ade4`): "**License:** Apache 2.0". There is no LICENSE file. Classification: ALLOWED (medium confidence).
- **SmolLM3-3B (Hugging Face).** Card text (commit `a07cc9a04f16`): section "License", "Apache 2.0". Classification: ALLOWED (medium confidence).
- **NVIDIA Nemotron Nano 9B v2** (commit `6533e8de2c68`). The card says "This model is ready for commercial use" and "Governing Terms: Use of this model is governed by the NVIDIA Open Model License Agreement." The agreement itself is UNREADABLE. Classification: NEEDS OWNER REVIEW.
- **Liquid LFM2-1.2B: "LFM Open License v1.0".** Read-at-source: `https://huggingface.co/LiquidAI/LFM2-1.2B/raw/main/LICENSE` (commit `40f3da0d0164`). It is Apache-style, with a commercial cap. "Threshold" is defined as "annual revenue of 10 million United States dollars ($10,000,000) or more", and section 5 says: "Any Commercial Use of the Work or a Derivative Work by a Legal Entity that exceeds the Threshold is not licensed under this Agreement." No clause restricts outputs. Classification: NEEDS OWNER REVIEW (directive 63.3 names LFM).

---

## 4. Dataset licences to check before distillation or retrieval

No specific dataset is reviewed here. These are the categories, and the questions to ask of each.

**Categories:**

1. **Teacher-generated synthetic data**, made by us or published by others. This includes "distilled" instruction sets built from a named model's outputs.
2. **Instruction and chat datasets** compiled from crowd work or from scraped conversations.
3. **Web crawls and their filtered derivatives**, such as Common-Crawl-based corpora.
4. **Financial and market text and data:** news, filings, transcripts, social posts and price data. Directive 37 already requires reading each provider's display and redistribution terms. Directive 63.3's named exception covers only "the HF trading-data mirrors".
5. **Evaluation and benchmark sets.** Directive 63.3 limits non-commercial eval sets to "internal scoring only, after a licence check".
6. **Retrieval corpora:** documentation, books, papers and Wikipedia-derived sets.

**Questions for each dataset:**

- What is the licence in the LICENSE file or card text? The Hub tag is not enough (63.3).
- Is it non-commercial or research-only? If so, it is never used for training (63.3), and an eval set is used for internal scoring only.
- Is it derived from another dataset or model? Then it inherits that parent's terms (63.3). For synthetic data, check which model generated it and that model's terms. Examples from this review: Qwen2's "can not use … any output therefrom to improve any other large language model", DeepSeek-V3's distillation clause, and OLMo-2 Instruct's Gemma Terms.
- Does it carry attribution duties (CC-BY), share-alike duties (CC-BY-SA, which would bind a published derivative dataset), or "no-derivatives" terms (CC-ND, which excludes training)?
- Does it contain personal data? If so, what lawful basis and retention terms come with it? This links to directive 63.7: user data never goes to an HF bucket.
- For scraped text, does the card state the source sites' terms or robots policy? If it states nothing, record it as UNVERIFIED.
- Is it gated? If so, the gate's terms must be read with the owner's account, as for the gated models in section 2.
- Record provenance for every dataset: URL, revision sha, date read and licence hash. Do this even for the owner-approved trading-data mirrors (63.3: "Record provenance and validate them anyway").

---

## 5. UNVERIFIED items and limits of this review

1. **Unreadable licences.** The six texts in section 2 were not read, so nothing is said about their content.
2. **Repos covered by tag only.** For these, the tag and API metadata were read but no LICENSE file was opened: Qwen3 repos other than Qwen3-8B and Qwen3-235B-A22B-Instruct-2507; Qwen2.5 Apache repos other than 7B-Instruct; DeepSeek-V3.1 and R1-0528; Phi-4-mini and Phi-4-reasoning; gpt-oss-120b; Mistral-7B-v0.3; Mixtral-8x7B; Qwen3-Omni. Each needs its own file read before download.
3. **Revision drift.** Licences can change between revisions; Yi did. Every ALLOWED entry holds only for the commit recorded above, or for the file read on 2026-12-03 where no commit is given.
4. **Namespace listings are partial.** The Hub API listings (`author=Qwen&search=Qwen3`, `search=Qwen2.5-`, `author=google&search=gemma`, limit 500) are search results, not a guaranteed complete inventory.
5. **Interpretation left to the owner.** This review does not decide:
   - whether "distributed or made available" (Qwen 5b, Llama 1.b.i) applies to an owner-only platform;
   - whether the platform is "commercial" for any licence;
   - how DeepSeek Attachment A's "binding, enforceable obligation" clause bears on automated order placement.
   These are for the owner, and for counsel if he wants one.
6. **What was not checked:** export-control and sanctions terms beyond the clauses quoted, the governing-law consequences (PRC law for Qwen and DeepSeek), and patent terms beyond the licence text.
7. **Not legal advice.** Nothing here authorises a download, a rented-GPU run, a fine-tune or a distillation run.

### Retrieval record

- **Date:** all sources were retrieved on 2026-12-03, through the session's HTTPS proxy.
- **Hosts:** `huggingface.co` (raw files and `/api/models` metadata) and `raw.githubusercontent.com` (Meta's licence files).
- **Refused by the proxy:** `ai.google.dev`, `mistral.ai`, `falconllm.tii.ae` and `www.nvidia.com`.
- **sha256 prefixes of the main files read:**

| File | sha256 prefix |
|---|---|
| Qwen3-8B LICENSE | `832dd9e00a68dd83` |
| Qwen2.5-72B LICENSE | `8aff84e2629edb09` |
| Qwen2.5-3B LICENSE | `ef52482bb7857330` |
| Qwen2-72B LICENSE | `7c7b8e244f6aa1ac` |
| Qwen3.8-Flash-Next LICENSE | `a0dc422560841fd6` |
| Qwen3.8-Max LICENSE | `a136bc4137ef3d7a` |
| Llama 3.1 LICENSE (GitHub) | `bf2eac60b81e5c5f` |
| Llama 3.2 LICENSE | `8cc15535a8a34b41` |
| Llama 3.3 LICENSE | `fb58d9a630ccc1dc` |
| Llama 3.1 USE_POLICY | `f456a3f5b15ab588` |
| Llama 3.2 USE_POLICY | `40e2777d7faa6bea` |
| Llama 3.3 USE_POLICY | `fac148bfbd9f515b` |
| DeepSeek-V3 LICENSE-MODEL | `ccfee4895df06bca` |
| DeepSeek-R1 LICENSE | `1c8f573e830ca9b3` |
| Mistral-Large-2411 card | `a8057b9ee06fb3aa` |
| Phi-4 LICENSE | `c49419617a6070bc` |
| Yi-34B LICENSE | `fef9a71a6fa3b558` |
| gpt-oss-20b LICENSE | `58d1e17ffe5109a7` |
| LFM2 LICENSE | `61d7e939a05911c7` |

- **Nothing kept:** no weights were downloaded, and no fetched file is committed to this repository.
