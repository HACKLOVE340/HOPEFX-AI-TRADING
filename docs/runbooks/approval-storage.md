# Authorized-scan approval storage

Approval and revocation state is security-sensitive. The production scan store
uses the canonical SQLAlchemy session (`database.connection.SessionLocal`) and
the tables created by Alembic revision `d1e2f3a4b5c6`. Later revisions, currently
`e2f3a4b5c6d7` (user session 2FA claim), build on top of it and do not remove these tables:

- `approval_records` stores the complete state transition and expiry data.
- `approval_revocations` stores one append-only revocation actor, timestamp,
  and reason for each approval.

There is **no production JSON fallback**. If the database, migration, or
backup contract cannot be proven, startup refuses to create the scan store.

## Required production configuration

The owner/deployment operator must provide all of the following before the
approval API is enabled:

```dotenv
APP_ENV=production
DATABASE_URL=postgresql+<supported-driver>://.../hopefx
BACKUP_DIR=/path/to/the/durable/backup/volume
APPROVAL_DB_BACKUP_VERIFIED=true
```

`DATABASE_URL` must point to PostgreSQL; SQLite and the implicit
`hopefx.db` fallback are refused. `BACKUP_DIR` must already be a writable,
durable mounted directory managed by the deployment's existing backup
workflow. `APPROVAL_DB_BACKUP_VERIFIED=true` is an owner attestation, not a
backup provider: set it only after that workflow has produced and successfully
verified restoration of a backup containing the approval tables. The
application does not invent, select, or silently substitute a backup service.

Before starting the service, run the canonical migration:

```bash
DATABASE_URL="$DATABASE_URL" alembic upgrade head
DATABASE_URL="$DATABASE_URL" alembic current   # must report e2f3a4b5c6d7 (head); d1e2f3a4b5c6 or later includes the approval tables
```

A missing variable, non-PostgreSQL URL, absent/unwritable backup directory,
false backup attestation, unavailable session, or missing migrated table is a
refusal. Fix the deployment contract rather than enabling the JSON state
files. Development and test environments may use the existing JSON state
store only when `APP_ENV` is not production; tests that exercise SQL storage
must inject the canonical SQLAlchemy session factory.
