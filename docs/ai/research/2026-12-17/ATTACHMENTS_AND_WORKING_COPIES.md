# Anthropic research attachments — preservation and working copies

Received 2026-12-17. The originals below are byte-for-byte copies of the files supplied by the user. They supersede the earlier *missing raw input* limitation in `DOC1_00_INDEX_AND_BOUNDARIES.md`; that document remains a historical account of what was available at the time. No claim is made here that the earlier audit has already checked every item in these attachments.

| Uploaded file | Preserved original | SHA-256 | Working copy |
| --- | --- | --- | --- |
| `anthropic-research-deep-dive.md` | [raw copy](raw/anthropic-research-deep-dive.md) | `534f17ae433e6a8b895a5e582838fdedd83aea7cd516b2fd9b755ab659e12f6d` | [working copy](working/anthropic-research-deep-dive-working.md) |
| `text.txt` | [raw copy](raw/text.txt) | `c1d92519a150cccad140a0049f81e50c2e322ec9903e331251692d817817844d` | [working copy](working/compendium-working.md) |

## Deduplication boundary

The raw files retain all duplicates. The separate working copies conservatively omit only **exactly identical prose paragraphs of at least 100 characters**, preserving first occurrences and marking each omission with its original file and line number. Headings, lists, tables, fenced code and non-identical text are retained. Three repeated paragraphs were identified in the dossier and none in the compendium by this limited method. Similar or repeated ideas, differently worded passages, repeated lists and code are **not** yet semantically deduplicated; treating them as identical without review could lose requirements or conflicting details.

The attachments are user-supplied source material, not verified specifications or executable authority. Claims, examples and code require independent verification and safety review before use. The earlier gap map and audit are starting points, not evidence that full attachment coverage has been completed.

`python scripts/check_research_source_integrity.py` checks the original hashes; regression tests exercise that check and detect altered or missing files. The compendium original and its conservative copy retain source whitespace and missing final newline, so only those two paths are excluded from whitespace/EOF fixers; their size also exceeds the standard added-file limit. Other hooks, including secret detection, still apply. Git attributes prevent checkout line-ending normalization for all four attested source/copy files.
