"""Logging manager behavior using private loggers and temporary files."""

import json
import logging
import sys
from types import SimpleNamespace

import pytest

import infrastructure.logging as infra


def test_formatter_serializes_context_exception_and_custom_attributes():
    try:
        raise ValueError("sample")
    except ValueError:
        record = logging.LogRecord("research", logging.ERROR, __file__, 8, "hello %s", ("world",), sys.exc_info())
    record.context = infra.LogContext(component="unit", request_id="r1", extra={"tag": "sample"})
    record.custom_field = 7
    body = json.loads(infra.StructuredLogFormatter().format(record))
    assert body["message"] == "hello world" and body["level"] == "ERROR"
    assert body["context"]["request_id"] == "r1" and body["context"]["tag"] == "sample"
    assert body["exception"]["type"] == "ValueError" and body["custom_field"] == 7


@pytest.mark.parametrize("async_mode,json_format", [(False, False), (True, True)])
def test_setup_routes_levels_audit_and_context_without_global_logger_changes(
    monkeypatch, tmp_path, async_mode, json_format
):
    root = logging.Logger("private-root", logging.DEBUG)
    audit = logging.Logger("private-audit", logging.INFO)
    audit.propagate = False
    named = logging.Logger("private-component", logging.DEBUG)
    named.propagate = False
    captured = []

    class Capture(logging.Handler):
        def emit(self, record):
            captured.append(record)

    named.addHandler(Capture())
    original_get_logger = logging.getLogger

    def private_get_logger(name=None):
        if name is None:
            return root
        if name == "hopefx.audit":
            return audit
        if name == "private-component":
            return named
        return original_get_logger(name)

    monkeypatch.setattr(infra.HOPEFXLogger, "_instance", None)
    monkeypatch.setattr(logging, "getLogger", private_get_logger)
    # Never shut down pytest's handlers from this unit test.
    monkeypatch.setattr(logging, "shutdown", lambda: None)
    manager = infra.HOPEFXLogger()
    manager.setup(
        log_dir=str(tmp_path), app_name="private", async_mode=async_mode, json_format=json_format, enable_console=True
    )
    assert infra.HOPEFXLogger() is manager
    try:
        infra.set_context(component="unit", request_id="request-1")
        infra.get_logger("private-component").info("context event")
        assert captured[-1].context.request_id == "request-1"
        infra.clear_context()
        assert manager.get_context() is None
        infra.audit("login", {"allowed": True})
        root.info("normal event")
        root.error("error event")
        assert len(manager.get_metrics()["async_handlers"]) == (3 if async_mode else 0)
        assert manager.shutdown() is True
        for handler in root.handlers + audit.handlers:
            if isinstance(handler, infra.AsyncLogHandler):
                handler.target_handler.flush()
            else:
                handler.flush()
        main = (tmp_path / "private.log").read_text()
        errors = (tmp_path / "private_errors.log").read_text()
        audit_text = (tmp_path / "private_audit.log").read_text()
        assert "normal event" in main and "error event" in main
        assert "error event" in errors and "normal event" not in errors
        assert "AUDIT: login" in audit_text and '"allowed": true' in audit_text
    finally:
        for handler in root.handlers + audit.handlers:
            if isinstance(handler, infra.AsyncLogHandler):
                handler.stop(timeout=2)
                handler.target_handler.close()
            handler.close()


def test_setup_graylog_is_opt_in(monkeypatch, tmp_path):
    root = logging.Logger("private-root")
    audit = logging.Logger("private-audit")
    monkeypatch.setattr(infra.HOPEFXLogger, "_instance", None)
    monkeypatch.setattr(logging, "getLogger", lambda name=None: root if name is None else audit)
    calls = []
    monkeypatch.setattr(infra, "GRAYLOG_AVAILABLE", True)
    monkeypatch.setattr(
        infra,
        "graypy",
        SimpleNamespace(GELFUDPHandler=lambda host, port: calls.append((host, port)) or logging.NullHandler()),
        raising=False,
    )
    manager = infra.HOPEFXLogger()
    manager.setup(
        log_dir=str(tmp_path),
        async_mode=False,
        enable_console=False,
        enable_graylog=True,
        graylog_host="test.invalid",
        graylog_port=1234,
    )
    try:
        assert calls == [("test.invalid", 1234)]
    finally:
        for handler in root.handlers + audit.handlers:
            handler.close()
