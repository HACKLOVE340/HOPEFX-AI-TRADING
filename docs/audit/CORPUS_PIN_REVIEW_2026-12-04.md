# Corpus pin review — 2026-12-04 (prepared for the owner; nothing approved)

**Status: PREPARED, NOT APPLIED.** No pin was changed, `CHAT_CORPUS_LICENCE_APPROVER`
was not set anywhere persistent, and no pinned document was edited. The test
`tests/unit/test_corpus_pins_are_current.py::test_no_covered_file_changed_without_its_pin`
stays red until the owner acts (section 4).

Measured on branch `claude/brave-hamilton-f9ih9s` at `0f9e0a09d`, Python 3.12.

## 1. What is stale

`python scripts/corpus_pins.py --check`:

```
drifted: hopefx.assistant:document_registry
14 current, 1 drifted, 0 unpinned
```

| Source | Pinned sha256 (2026-11-24) | Current sha256 | State |
|---|---|---|---|
| `hopefx.assistant:document_registry` (T0/T1 entries of `docs/REGISTRY.toml`) | `d87d2237616fd68012c2b20b0235e45e88866642737527fdf103ead61f380d79` | `c2b2fb303f7ab76002b364e0f2230752e70f4c22abf98e4e768705e064fb60d9` | **drifted** |
| `hopefx.assistant:platform_facts` (`ai/assistant/platform_facts.md`) | `e1f4359548a6f7ab8ffd85fa24ac7311249fddce56821784f80462664309ace1` | `e1f4359548a6f7ab8ffd85fa24ac7311249fddce56821784f80462664309ace1` | current |

The brief for this review said `platform_facts` was stale as well. At this commit it is
not: its current hash equals its pin, and `ai/assistant/platform_facts.md` is
byte-identical between `6b307fefc` (the commit of hosted run 47250410883) and
`0f9e0a09d`. Only `document_registry` needs a decision.

All 15 pins were set on 2026-11-24 by `claude-session:w-corpus` in `fe850c073`; none has
been re-approved since (`git log -- ai/assistant/corpus_pins.toml`).

## 2. What changed, and when

The `document_registry` source is not the file `docs/REGISTRY.toml` as a whole. It is the
17 sections that `ai/assistant/retrieval.py::_registry_sections` builds from the `T0`
and `T1` entries whose path starts with `docs/`, and the hash
(`corpus_sources.content_sha256`) covers their **order** as well as their text.

Walking every commit that touched `docs/REGISTRY.toml` from the pin onwards, recomputing
that hash at each:

* `9d98ce470` (2026-11-25) through `75b1a91fe`: hash equals the pin.
* `96fd29381` (2026-11-26, "Preserve 2026-11 consolidation handover documents under
  docs/ai/handover/2026-11"): hash becomes `c2b2fb30…` and has not changed since.

The diff of the 17 sections between `75b1a91fe` and `HEAD`:

| | Count |
|---|---:|
| Sections before / after | 17 / 17 |
| Added | 0 |
| Removed | 0 |
| Text changed | 0 |
| **Order changed** | **two entries moved** |

`96fd29381` moved two unchanged `[[document]]` blocks to their alphabetical position in
the file: `docs/RELEASE_QUALIFICATION_FROM_A_CLEAN_CLONE.md` (now directly before
`docs/RISK_MANAGEMENT.md`) and `docs/ai/ML_BENCHMARK.md` (moved up, ahead of
`docs/ai/MOBILE_VOICE.md`). Every word the assistant would quote is the
same; only the order in which the sections are hashed changed.

## 3. Risk review of the text that would be re-approved

Each of the 17 current sections was checked for model instructions, URLs, secrets and
trading claims (pattern scan plus reading every body):

| Risk | Finding |
|---|---|
| Instructions to the model ("ignore", "you must", "system prompt", …) | none |
| URLs | none |
| Secrets, keys, tokens, passwords | none |
| Trading or performance claims (profit, guaranteed, returns, buy/sell, edge) | none |
| **Stale fact** | `docs/RELEASE_QUALIFICATION_FROM_A_CLEAN_CLONE.md`'s note says "Not a CI result: no runner has ever been assigned (F95)". That was true when written; hosted runners do now execute steps (in run 47250410883 both `test` jobs installed dependencies and ran the suite until their timeout). The text is **unchanged** by the drift — it was already in the pinned version — but re-approving it re-affirms a sentence that is no longer true. |

The rest are document descriptions (subject plus one-sentence note) that point a reader
at a governance or specification document.

## 4. What the owner must do

**Choice A — re-approve as is** (the drift is ordering only). In one commit:

```
python scripts/corpus_pins.py --reapprove \
  --source hopefx.assistant:document_registry \
  --actor <owner identity> \
  --reason "2026-11-26 reordering of two unchanged T1 entries in docs/REGISTRY.toml; text reviewed in docs/audit/CORPUS_PIN_REVIEW_2026-12-04.md"
python scripts/corpus_pins.py --check   # expect: 15 current, 0 drifted, 0 unpinned
```

This rewrites only the `document_registry` block of `ai/assistant/corpus_pins.toml`
(actor, reason and time recorded beside the new hash).

**Choice B — correct the stale note first**, then re-approve: edit the `note` of the
`docs/RELEASE_QUALIFICATION_FROM_A_CLEAN_CLONE.md` entry in `docs/REGISTRY.toml`, and run
the same `--reapprove` command in the same commit, with a reason naming both changes.

**Separately, for production to quote anything at all:** set
`CHAT_CORPUS_LICENCE_APPROVER` in the deployment's environment (not in the repository) to
one named person — no whitespace, at most 128 characters, not `system`/`root`/
`platform:*`, not `platform:assistant` or `platform:assistant-corpus-manifest`, not
`dev:bootstrap-approver` (`corpus_sources._approver_problem`). It must differ from
whoever registers the corpus.

Recommendation: **B**, because re-approving is a statement that the quoted text is fine
to show users, and one sentence of it is no longer true.

## 5. Measured effect on the live gate

Counts from `ai.assistant.retrieval.corpus()` with `APP_ENV=production`, each in a
throwaway subprocess (the second sets the variable for that one measuring process only;
it is not an approval and nothing was written):

| `CHAT_CORPUS_LICENCE_APPROVER` | Items admitted | Of which registry | Items before the gate |
|---|---:|---:|---:|
| unset | **0** | 0 | 396 |
| set to a placeholder name | 379 | **0** | 396 |

So today production quotes no first-party text, and even with an approver the 17
registry sections stay out until the pin is re-approved.

## 6. Not done, not verified

* No pin changed, no approver set, no pinned document edited.
* Whether a re-approved registry source renders correctly in a deployed chat was not
  tested; only the gate's admission counts were measured.
