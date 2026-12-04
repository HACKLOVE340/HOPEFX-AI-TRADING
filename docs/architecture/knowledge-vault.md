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

**Owner override, 2026-12-04:** pinned Qwen weights are ALSO backed up to the private HF
repo. Opt-in, default unchanged: `build_placement(..., hf_backup_classes=("third_party_pinned",))`
makes that class irreplaceable and its backup goes only to `hf` (`class_backup_partner`);
no approval, no backup (refused, never redirected). HF free private storage is 100 GB
(storage-limits doc, cached 2026-12-03); the full ~151 GB bf16 plan exceeds it, so it needs
PRO (1 TB, then $18/TB/month) or a first 4B/8B-only backup (24 GB). Nothing is uploaded
without a per-run approval (directive 63).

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

## Boundary guard and Hugging Face Storage Buckets (directive 63.7)

Owner rule: nothing leaves our boundary without the owner's approval for that
run, and trading data, user data, credentials, Dukascopy and CANDOR never go to
an HF bucket. A backend with `external = True` (`HfPrivateRepoBackend`) is
"outside"; `LocalVolumeBackend` is inside.

* **Default: nothing leaves.** Without an approval, an automatic placement
  stays on the local backend even for zones whose preferred backend is HF.
  Naming an external backend without an approval is refused
  (`BoundaryViolation`).
* **Closed restricted set** `RESTRICTED_CLASSES` = `trading_data`, `user_data`,
  `credentials`, `dukascopy`, `candor`: refused on an external backend always.
  No flag, approval or environment variable can unlock them; the module reads
  none (a test parses it to prove so). Class names are normalised first
  (`Trading-Data` is `trading_data`).
* **Fail closed on the class.** Only `EXPORTABLE_CLASSES` may leave
  (`public_reference`, `own_research`, `public_eval`, `third_party_pinned`,
  `registry_snapshot`). A missing or unknown class is refused.
* **Per-run approval.** A `BoundaryApproval` (run id, proposer, approver other
  than the proposer, reason, expiry, and `max_uses` (default one) and/or
  `byte_budget`) is required for every write that leaves: `put`, `move` onto
  an external backend, `backup` onto one, `snapshot_registry`. Spend is
  recorded in the audit log (`boundary_release`) before the bytes move, so an
  exhausted approval stays exhausted after a restart.
* **Backups.** A restricted object is only ever backed up to a non-external
  backend. If irreplaceable and restricted with no such backend, the `put`
  fails (backups are mandatory); a later backup is refused with the reason,
  never skipped (`backup_pending` reports `refused: ...`). A registry snapshot
  to an external backend is refused while any restricted object is registered,
  because the log describes it. A non-restricted backup to an external backend
  reuses the approval given to `put`, or one passed to `backup`.
* **Restore from external is allowed** (reads only). Restoring onto an external
  primary is refused for a restricted or unknown class.

### Storage Buckets adapter

`ai/data_platform/hf_bucket.py::HfBucketClient` implements the injected
`HfClient` interface over a `BucketApi` protocol (`put_object`, `get_object`,
`list_objects`, `delete_object`, `usage(prefix)`), so
`HfPrivateRepoBackend(HfBucketClient(api, prefix="vault"), capacity)` works
unchanged. It imports no hub library, makes no network call and sees no token.

* **Prefix confinement.** Every key is forced under the configured prefix.
  Traversal, absolute or empty paths, NUL, backslash, `.`/`..`, `~`, `%`
  and any non-whitelisted segment are refused; `list_files` drops anything the
  API returns outside the prefix; `usage` counts the prefix only. An existing
  bucket's other data (for example the earlier project's ~1.1 GB under
  `Hopefx/multimodal-knowledge-agent-...`) is never read, listed, overwritten or
  deleted: tests run a fake bucket pre-populated with such objects.
* **Non-versioned bucket: an overwrite or a delete is final.** Keys are
  content-addressed (last segment is the sha256 of the bytes); a write never
  replaces a key holding different bytes (`KeyCollision`); the same bytes again
  write nothing. sha256 verification on read-back and the opposite-backend
  backup are therefore the only safety net.
* **Delete** works only inside `armed_delete(audit_ref)`, which
  `HfPrivateRepoBackend.delete` opens on the existing two-person audited path.

**Real calls (2026-12-04): `ai/data_platform/hf_bucket_hub.py::HubBucketApi`.**
It is the `BucketApi` over the huggingface_hub Storage Buckets functions, as
documented for huggingface_hub v2.5 (read at source 2026-12-04):
`batch_bucket_files(bucket_id, add=[(bytes, path)])` to write,
`batch_bucket_files(bucket_id, delete=[path])` to delete,
`download_bucket_files(bucket_id, files=[(path, local)])` into a temporary
directory that is removed afterwards, and `list_bucket_tree(bucket_id,
prefix=, recursive=True)` for listing and `usage` (files under the prefix only,
never `bucket_info()`'s whole-bucket size). The hub object is INJECTED;
`from_huggingface_hub()` builds one lazily and passes no credential, so the
module never reads, stores or logs a token (an AST test enforces it).

* Writes and deletes need the adapter's OWN per-run `BoundaryApproval`, checked
  at construction and again on every write (expiry, `max_uses`, `byte_budget`
  spent by the adapter). Without one it is read-only, so `Placement`'s approval
  alone cannot make it write (defence in depth, tested end to end). The
  adapter counts uses and bytes per INSTANCE, not per `run_id`: two adapters
  built with one approval each get the full budget, so `max_uses=1` is not
  single-use across instances.
* A bucket id matching `*/multimodal-knowledge-agent*` (the earlier project's
  bucket) refuses a write approval outright (`ProtectedBucket`); reading it is
  allowed.
* `pytest --noconftest tests/unit/test_hf_bucket_hub_api.py` runs every call
  against a fake hub.

**Unverified against the live API:** no call has been made to the Hub from this
repository; huggingface_hub is not installed here; the call shapes are from the
documentation only. A first live run is a boundary crossing and needs the
owner's approval for that run (directive 63).

## Not built

* No live Hugging Face transfer has run; nothing constructs `HubBucketApi` in
  production, and credential handling is left to the hub library.
* No GPU or model work; nothing wired into chat, trading or startup.
* The placement registry is rebuilt from the audit log only when `audit_path`
  is set; with no path it is in memory.
* Nothing schedules the periodic jobs below by itself; a caller (an admin job,
  cron) must call `run_if_due`.
* No real third-location store exists: only `MemoryColdStore`.

## Periodic jobs (2026-12-04)

`ai/data_platform/backup_schedule.py`. `PeriodicRunner` runs a job at most once
per interval on an injected clock and keeps its state in a JSON file written
atomically; a run that started and never finished is due again at once
(resumed, not skipped), and a corrupt or foreign state file is refused rather
than reset. `schedule_backups` is the `backup_pending()` sweep through a runner.

**Third-location export.** Both backends are under one owner's accounts: two
backends protect against losing one, not against losing the account or a shared
mistake. `plan_third_location_export(placement, store)` lists every
IRREPLACEABLE object whose class is in `EXPORTABLE_CLASSES` and is not yet
verified at the store; restricted and unclassified objects are listed as
refused with the reason. `execute_third_location_export` needs a valid per-run
`BoundaryApproval`, re-checks each object's class from the registry (a forged
plan cannot carry a restricted object), stops at `max_uses` / `byte_budget`,
reads each copy back and checks its sha256, and skips what is already there, so
a run resumes. Its budget is counted per call, not per `run_id`: a second call
with the same approval starts a fresh count. The store is injected (`ColdStore`); only `MemoryColdStore`
exists. `Placement.locations()` is the read-only view it plans from.
`pytest --noconftest tests/unit/test_vault_backup_schedule.py`
* The two-backend rule assumes exactly two backends; with more, "opposite" is
  the first other backend by name.

## The owner's volume: locations A and B, departments (2026-12-04)

`ai/data_platform/volume.py` is a layer over `placement.py`; the six zones,
exactly-one-primary placement, quotas, the boundary guard and the audit log are
unchanged. Owner decisions: MASTER_OUTSTANDING §A29.

* **Capacity.** `parse_size` is exact (`"70TB"` = 70 x 10^12 bytes; `TiB` is
  2^40). `VolumePlan.validate` refuses more than 70 TB of internal capacity,
  warns below the 50 TB target, and refuses a `Reserve` (fraction and/or
  absolute floor, the larger wins) that leaves a location nothing.
* **Locations.** `LocationGroup` is one `Backend` over several
  `LocalVolumeBackend` roots: a write goes to the root with the most free space
  (optionally capped by the device's real free space), is read back and
  re-hashed, and is removed if it does not verify. `Placement.backup_partner`
  (new, optional; `None` keeps the old first-other-by-name rule) makes backups go
  to the opposite LOCATION: A->B, B->A, and an `hf` primary to A. A restricted
  class is still never backed up onto an external backend, and is refused on HF
  with or without an approval.
* **Departments.** `VaultDepartment` (owner, zone, namespace, default class,
  quota, allowed locations) through `DepartmentRegistry.put`, which tags the
  object's put metadata. Not `ai.departments`, which groups agent actions.
* **Integrity and capacity.** `scrub()` re-hashes primaries and checks backups in
  hash order, saving its cursor after every object so an interrupted pass
  resumes; it reports and never repairs, and refuses a corrupt state file.
  `capacity_report()` gives per-location use and free space, zone use, and the
  irreplaceable bytes that are stored twice. `scripts/vault_capacity_plan.py`
  prints the planned content (about 150-200 GB), the doubling for backups, and
  no price.
* **Setup.** `scripts/vault_volume_setup.py` (`ai/data_platform/volume_setup.py`)
  is a dry run unless `--apply`; it refuses relative and system paths, the home
  directory itself and anything inside the repository, warns when a root is not
  a mount point or when A and B share a device, refuses a root without the free
  space its plan claims, and writes `hopefx-vault/` (0700) with
  `vault-config.json` and `vault-manifest.json` (0600, the config's sha256).
  `scripts/vault_volume_verify.py` re-checks modes, the manifest hash, devices
  and free space, and never repairs.

`pytest --noconftest tests/unit/test_vault_volume_layer.py` (temp directories and
injected `stat`/`statvfs`/`ismount` only). **Not verified:** no real disk, mount
or 50-70 TB volume has been used; nothing is wired into the app; no download.
