"""Unavailable approval storage must never turn a stale file into authority."""

from types import SimpleNamespace
from unittest.mock import Mock

from api import nucleus


def test_distributed_consume_exception_never_falls_back_to_file(monkeypatch):
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    store = Mock()
    store.getdel.return_value = (True, {"operator_id": "alice"})
    store.get.side_effect = RuntimeError("index unavailable")
    monkeypatch.setattr(nucleus, "_config_store", store)
    load = Mock(return_value={"token": {"operator_id": "alice"}})
    monkeypatch.setattr(nucleus, "_load_approval_store", load)
    assert nucleus._consume_approval("token", SimpleNamespace(sub="alice")) is None
    load.assert_not_called()


def test_distributed_issue_exception_never_reports_file_success(monkeypatch):
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    store = Mock()
    store.set.side_effect = RuntimeError("database unavailable")
    monkeypatch.setattr(nucleus, "_config_store", store)
    file_write = Mock(return_value=True)
    monkeypatch.setattr(nucleus, "_save_approval_file", file_write)
    token = SimpleNamespace(
        token="token", action="test", granted_level="execute_approved", operator_id="alice", created_at=1, expires_at=2
    )
    assert nucleus._store_approval(SimpleNamespace(sub="alice"), token) is False
    file_write.assert_not_called()


def test_file_only_backend_cannot_issue_or_consume_approvals(monkeypatch):
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", False)
    file_write = Mock(return_value=True)
    monkeypatch.setattr(nucleus, "_save_approval_file", file_write)
    token = SimpleNamespace(
        token="token", action="test", granted_level="execute_approved", operator_id="alice", created_at=1, expires_at=2
    )
    assert nucleus._store_approval(SimpleNamespace(sub="alice"), token) is False
    assert nucleus._consume_approval("token", SimpleNamespace(sub="alice")) is None
    file_write.assert_not_called()


def test_distributed_bulk_write_exception_never_falls_back(monkeypatch):
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    store = Mock()
    store.set.side_effect = RuntimeError("database unavailable")
    monkeypatch.setattr(nucleus, "_config_store", store)
    file_write = Mock(return_value=True)
    monkeypatch.setattr(nucleus, "_save_approval_file", file_write)
    assert nucleus._save_approval_store({"token": {"operator_id": "alice"}}) is False
    file_write.assert_not_called()


def test_ambiguous_token_write_is_not_reported_as_success(monkeypatch):
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    store = Mock()
    store.set.return_value = None
    monkeypatch.setattr(nucleus, "_config_store", store)
    token = SimpleNamespace(
        token="token", action="test", granted_level="execute_approved", operator_id="alice", created_at=1, expires_at=2
    )
    assert nucleus._store_approval(SimpleNamespace(sub="alice"), token) is False
