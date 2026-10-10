"""Audit allocation must serialize before reading the head across processes."""

from __future__ import annotations

import multiprocessing

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Query, Session, sessionmaker

from compliance.compliance_manager import ComplianceManager
from database.models import AuditLogEntry


def _append_from_process(url, entered, release, head_read, result, *, pause):
    engine = create_engine(url, connect_args={"timeout": 5})

    class ObservedQuery(Query):
        def first(self):
            head = super().first()
            head_read.set()
            return head

    class ControlledSession(Session):
        def __enter__(self):
            if not pause:
                entered.set()
            return super().__enter__()

        def add(self, instance, _warn=True):
            if pause:
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("first audit writer was not released")
            return super().add(instance, _warn=_warn)

    try:
        manager = ComplianceManager(sessionmaker(engine, class_=ControlledSession, query_cls=ObservedQuery))
        result.put(manager.log_capability_invocation({"requester_id": "first" if pause else "second"}))
    finally:
        engine.dispose()


def test_separate_processes_cannot_read_the_same_empty_head(tmp_path):
    url = f"sqlite:///{tmp_path / 'coordination.sqlite'}"
    engine = create_engine(url)
    AuditLogEntry.__table__.create(engine)
    ctx = multiprocessing.get_context("spawn")
    first_entered, second_entered, release, first_read, second_read = (ctx.Event() for _ in range(5))
    result = ctx.Queue()
    first = ctx.Process(
        target=_append_from_process, args=(url, first_entered, release, first_read, result), kwargs={"pause": True}
    )
    second = ctx.Process(
        target=_append_from_process, args=(url, second_entered, release, second_read, result), kwargs={"pause": False}
    )
    first.start()
    try:
        assert first_entered.wait(5)
        assert first_read.is_set()
        second.start()
        assert second_entered.wait(5)
        overlapped = second_read.wait(0.3)
    finally:
        release.set()
        for process in (first, second):
            if process.pid is not None:
                process.join(8)
                if process.is_alive():
                    process.terminate()
                    process.join(2)
    try:
        assert first.exitcode == second.exitcode == 0
        assert [result.get(timeout=2), result.get(timeout=2)] == [True, True]
        with sessionmaker(engine)() as session:
            rows = session.scalars(select(AuditLogEntry).order_by(AuditLogEntry.id)).all()
            assert [row.sequence_number for row in rows] == [1, 2]
        assert not overlapped, "second process read genesis before first committed"
    finally:
        result.close()
        result.join_thread()
        engine.dispose()


def test_busy_database_refuses_without_advancing_head_then_recovers(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'busy.sqlite'}", connect_args={"timeout": 0.02})
    AuditLogEntry.__table__.create(engine)
    manager = ComplianceManager(sessionmaker(engine))
    with engine.connect() as blocker:
        blocker.exec_driver_sql("BEGIN IMMEDIATE")
        assert manager.log_capability_invocation({"requester_id": "operator-1"}) is False
        assert manager._sequence == 0
        assert manager._audit_log == []
        blocker.rollback()
    assert manager.log_capability_invocation({"requester_id": "operator-1"}) is True
    assert manager.get_audit_log()[0]["sequence_number"] == 1
    engine.dispose()


def test_reused_session_is_refused_before_committing_other_work(tmp_path):
    from contextlib import contextmanager

    engine = create_engine(f"sqlite:///{tmp_path / 'reused.sqlite'}")
    AuditLogEntry.__table__.create(engine)
    factory = sessionmaker(engine)

    @contextmanager
    def reused():
        with factory() as session:
            session.query(AuditLogEntry).first()
            yield session

    manager = ComplianceManager(reused)
    assert manager.log_capability_invocation({"requester_id": "operator-1"}) is False
    with factory() as session:
        assert session.scalar(select(AuditLogEntry)) is None
    engine.dispose()


def test_connection_bound_session_cannot_acknowledge_an_outer_transaction(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'outer.sqlite'}")
    AuditLogEntry.__table__.create(engine)
    with engine.connect() as connection, connection.begin():
        manager = ComplianceManager(sessionmaker(connection))
        assert manager.log_capability_invocation({"requester_id": "operator-1"}) is False
        assert manager._sequence == 0
    engine.dispose()


def test_autocommit_factory_cannot_leave_a_row_after_commit_refusal(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'autocommit.sqlite'}", isolation_level="AUTOCOMMIT")
    AuditLogEntry.__table__.create(engine)

    class RefusedCommit(Session):
        def commit(self):
            self.flush()
            raise RuntimeError("injected commit refusal")

    manager = ComplianceManager(sessionmaker(engine, class_=RefusedCommit))
    assert manager.log_capability_invocation({"requester_id": "operator-1"}) is False
    with sessionmaker(engine)() as session:
        assert session.scalar(select(AuditLogEntry)) is None
    assert manager._sequence == 0
    manager.set_session_factory(sessionmaker(engine))
    assert manager.log_capability_invocation({"requester_id": "operator-1"}) is True
    assert manager.get_audit_log()[0]["sequence_number"] == 1
    engine.dispose()


def test_shared_connection_pool_cannot_rollback_an_acknowledged_write():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy.pool import StaticPool

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    AuditLogEntry.__table__.create(engine)
    entered, release = Event(), Event()

    class PausedCommit(Session):
        def commit(self):
            self.flush()
            entered.set()
            if not release.wait(5):
                raise RuntimeError("shared-connection writer was not released")
            return super().commit()

    first = ComplianceManager(sessionmaker(engine, class_=PausedCommit))
    second = ComplianceManager(sessionmaker(engine))
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(first.log_capability_invocation, {"requester_id": "first"})
            try:
                if entered.wait(2):
                    second.log_capability_invocation({"requester_id": "second"})
            finally:
                release.set()
            acknowledged = pending.result(timeout=5)
        with sessionmaker(engine)() as session:
            rows = session.scalars(select(AuditLogEntry)).all()
            assert not acknowledged or any(row.actor == "first" for row in rows)
    finally:
        engine.dispose()


def test_same_thread_nested_sessions_cannot_rollback_an_acknowledged_write(tmp_path):
    from sqlalchemy.pool import SingletonThreadPool

    engine = create_engine(f"sqlite:///{tmp_path / 'same-thread.sqlite'}", poolclass=SingletonThreadPool)
    AuditLogEntry.__table__.create(engine)
    nested = ComplianceManager(sessionmaker(engine))

    class NestedCommit(Session):
        def commit(self):
            self.flush()
            nested.log_capability_invocation({"requester_id": "nested"})
            return super().commit()

    try:
        first = ComplianceManager(sessionmaker(engine, class_=NestedCommit))
        acknowledged = first.log_capability_invocation({"requester_id": "first"})
        with sessionmaker(engine)() as session:
            rows = session.scalars(select(AuditLogEntry)).all()
            assert not acknowledged or any(row.actor == "first" for row in rows)
    finally:
        engine.dispose()


def test_nonpooled_file_connections_preserve_committed_acknowledgement(tmp_path):
    from sqlalchemy.pool import NullPool

    engine = create_engine(f"sqlite:///{tmp_path / 'nonpooled.sqlite'}", poolclass=NullPool)
    AuditLogEntry.__table__.create(engine)
    try:
        manager = ComplianceManager(sessionmaker(engine))
        assert manager.log_capability_invocation({"requester_id": "operator-1"}) is True
        with sessionmaker(engine)() as session:
            assert session.scalar(select(AuditLogEntry)).sequence_number == 1
    finally:
        engine.dispose()
