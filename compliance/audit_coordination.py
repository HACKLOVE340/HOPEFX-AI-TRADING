"""Transaction ownership and cross-process allocation for SQLite audit writes.

PostgreSQL retains its existing path until its coordination has runtime proof.
"""

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool, QueuePool

from database.models import AuditLogEntry


def coordinate_sqlite_audit_append(session: Session) -> None:
    """Acquire SQLite writer ownership before reading even an empty audit head.

    The caller must keep head read, insert and commit in this same session.
    A fresh Engine-bound session ensures commit owns the durable transaction.
    Other database dialects remain outside this SQLite-only guard.
    """
    bind = session.get_bind(mapper=AuditLogEntry)
    if bind.dialect.name != "sqlite":
        return
    if not isinstance(bind, Engine):
        raise ValueError("Audit allocation requires an Engine-bound session")
    # Shared-connection pools can roll back another Session on refusal. Reject
    # them before checkout; supported pools lease distinct connections.
    if not isinstance(bind.pool, (QueuePool, NullPool)):
        raise ValueError("Audit allocation requires an exclusive connection pool")
    if session.in_transaction() or session.new or session.dirty or session.deleted:
        raise ValueError("Audit allocation requires a fresh clean session")
    connection = session.connection(
        bind_arguments={"mapper": AuditLogEntry}, execution_options={"isolation_level": "SERIALIZABLE"}
    )
    if connection.get_isolation_level() != "SERIALIZABLE":
        raise ValueError("Audit isolation could not be established")
    connection.exec_driver_sql("BEGIN IMMEDIATE")
