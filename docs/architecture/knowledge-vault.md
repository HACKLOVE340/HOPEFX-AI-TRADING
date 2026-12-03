# Knowledge vault

Status: additive, unit-tested, **unwired**. Nothing here is called from app
startup, chat, trading, risk, staleness, drift or the kill switch. Evidence is
unit tests with an in-memory fake Hugging Face client and a temp directory
(`pytest --noconftest tests/unit/test_knowledge_vault.py`). No real HF client is
wired, no network is used, nothing runs on a GPU.

| Module | Role |
|---|---|
| `ai/data_platform/placement.py` | zones, two backends, `Placement` registry, quotas, backups, restore, hash-chained audit, `verify()` |
| `ai/knowledge/ingest.py` | governed ingestion into `raw_documents`; `index_asset` |
| `ai/data_platform/lake.py` | unchanged; local raw zone and tables |
| `ai/vault/protected.py` | unchanged; a protected-paths floor, holds no data |

## Zones (fixed set)

`raw_documents`, `derived_indexes`, `eval_sets`, `distillation_data`,
`model_artifacts`, `backups`. Each has its own allowed content kinds; the same
bytes cannot be filed under two zones (`ZoneConflict`).

## Primary placement: exactly one backend

Backends are the owner's local volume (`LocalVolumeBackend`: root-confined,
sha256-addressed, traversal and symlinks refused) and a private Hugging Face
repo (`HfPrivateRepoBackend`, reached only through an injected client with
`upload_file`, `download_file`, `list_files`, `repo_size`, `delete_file`; no hub
import, no token handling here). **Every object's primary copy lives in exactly
one backend**; re-putting the same hash is a no-op. Moving a primary is an
explicit, two-person, audited operation: copy, read back and re-hash, record the
new location, then delete the old copy. A failure before the record leaves the
original untouched.

## Backup policy (owner rule: backups are required)

"Exactly one backend" is about PRIMARY copies. On top of it:

| Class | Examples | Rule |
|---|---|---|
| IRREPLACEABLE | own trained models and checkpoints, eval sets, distillation data, ingested vault documents, the audit log / placement registry | needs a sha256-**verified backup** on the **opposite** backend, in the backups area (kept in the `backups` zone's accounting) |
| REPRODUCIBLE | derived indexes, third-party weights pinned by a manifest (`meta origin=third_party_pinned` + `manifest_sha256`), objects in the `backups` zone | no backup required |

Anything not provably rebuildable is classified irreplaceable
(`default_criticality`; the classifier is injectable).

* Backup state per object: `none` / `pending` / `verified` / `stale`. A put of an
  irreplaceable object returns `backup == "pending"` (and so does an ingest
  result) until `Placement.backup()` has copied and re-hashed it. `stale` means a
  previously verified copy no longer hashes (`backup_state(check=True)`).
* `verify()` re-hashes primaries and backups and **fails** (`report.ok` is
  False) for any missing/corrupt object and any irreplaceable object without a
  verified backup. It never repairs.
* `restore()` copies back from a verified backup, re-hashes, and audits it. A
  healthy primary is never replaced without an approver other than the proposer;
  a lost or corrupt primary is recoverable by the proposer alone.
* Moving an irreplaceable primary onto the backend holding its backup re-homes
  the backup (state returns to `pending`). Deleting an object deletes its backup
  copy in the same audited operation (reason + a different approver).
* `snapshot_registry()` stores the audit log (from which the location map is
  replayed) in the `backups` zone on the backend opposite the live log file.

## Capacity math

Total capacity is the **sum of the configured backend capacities**
(`Placement.total_capacity()`), e.g. volume + the Hugging Face free tier
(documented as 100 GB at docs.huggingface.co storage-limits; it is a configured
number, never hard-coded). It is not unlimited, and partitioning does not reduce
it: each zone has a reserved minimum, the remainder is a shared overflow pool,
and a zone may borrow from the pool but cannot use another zone's reserved
minimum.

**Irreplaceable data consumes capacity twice**: the primary is charged to its
zone and a backup of equal size is charged to the `backups` zone and to the
opposite backend (space promised to a pending backup is counted before the copy
exists). A write that would leave no room for its required backup is refused
(`CapacityExceeded` / `QuotaExceeded`). Usable irreplaceable capacity is
therefore roughly half the total; reproducible data uses the full size once.

## Audit

Every put, move, delete (proposal, intent, completion), backup, restore and
snapshot is appended to a hash-chained log (optionally persisted as JSONL;
`AuditTampered` on load if the chain breaks). Deletion needs a reason and an
approver other than the proposer.

## Ingestion

`ingest_document` accepts a document only if its source is registered in
`ai.knowledge` and provenance (origin, retrieved_by, tz-aware retrieved_at) is
given; scans content with `ai.guardrails.output.scan_output` and refuses secrets;
dedupes by sha256; stores into `raw_documents`; **never changes a flag or an
asset's lifecycle state**. Indexing happens only through `can_retrieve(asset)`
(source flag + approved licence review + approved-or-later asset); `can_train` is
reported separately and is never implied. `dry_run=True` returns the plan.

## Not built

* No real Hugging Face client wiring, token handling or network transfer.
* No GPU or model work; nothing wired into chat, trading or startup.
* The placement registry is rebuilt from the audit log only when `audit_path`
  is set; with no path it is in memory.
* Backups are not scheduled: something must call `backup_pending()`.
* **Future work, not built: a periodic third-location export of irreplaceable
  objects** (a copy outside both backends, e.g. cold storage or an offline
  drive). Both backends are under one owner's accounts; two backends protect
  against losing one, not against losing the account or a shared mistake.
* The two-backend rule assumes exactly two backends; with more, "opposite" is
  the first other backend by name.
