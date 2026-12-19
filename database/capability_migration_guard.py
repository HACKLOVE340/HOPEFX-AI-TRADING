"""Lock and verify capability history before an otherwise destructive downgrade.

This supports only reviewed dialects. The lock is held by the Alembic
transaction through the schema change, preventing concurrent issuance between
the check and the DDL. It does not authorize deleting any populated history.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

_ALLOWED_COLUMNS = frozenset(
    {
        "capability_digest",
        "capability_binding_digest",
        "capability_consumed_at",
        "capability_revoked_at",
        "capability_order_key",
    }
)


def require_empty_capability_history(conn: Any, columns: Sequence[str]) -> None:
    """Refuse unless reviewed columns are present and no row has any state."""
    if not columns or not set(columns) <= _ALLOWED_COLUMNS:
        raise RuntimeError("unsupported capability history check")
    if not conn.in_transaction():
        raise RuntimeError("capability downgrade requires a transaction")
    dialect = conn.dialect.name
    if dialect == "postgresql":
        # A fresh snapshot after acquiring the lock is essential: repeatable
        # read could inspect a snapshot from before an issuance committed.
        if conn.get_isolation_level() != "READ COMMITTED":
            raise RuntimeError("capability downgrade requires READ COMMITTED isolation")
        conn.execute(sa.text("LOCK TABLE risk_decisions IN ACCESS EXCLUSIVE MODE"))
    elif dialect == "sqlite":
        # A no-op write starts a SQLite write transaction even if Alembic has
        # so far only performed reads; it blocks another writer until commit.
        conn.execute(sa.text("UPDATE risk_decisions SET capability_digest = capability_digest WHERE 1 = 0"))
    else:
        raise RuntimeError(f"unsupported capability downgrade database dialect: {dialect}")
    actual = {item["name"] for item in sa.inspect(conn).get_columns("risk_decisions")}
    if not set(columns) <= actual:
        raise RuntimeError("capability downgrade cannot verify missing history columns")
    # All identifiers were checked against the fixed allowlist above; none is
    # supplied by a caller of the migration or interpolated as a SQL value.
    predicates = " OR ".join(f"{column} IS NOT NULL" for column in columns)
    query = sa.text(f"SELECT 1 FROM risk_decisions WHERE {predicates} LIMIT 1")
    present = conn.execute(query).first()
    if present is not None:
        raise RuntimeError("capability history exists; downgrade cannot safely discard it")
