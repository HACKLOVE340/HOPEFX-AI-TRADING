# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Logging Infrastructure
Structured logging with JSON output, log rotation, and remote shipping
"""

import json
import logging
import logging.handlers
import os
import queue
import sys
import threading
import traceback
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any, Optional

logger = logging.getLogger(__name__)
import socket
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import importlib
import importlib.util as _importlib_util

JSON_LOGGER_AVAILABLE = _importlib_util.find_spec("pythonjsonlogger") is not None

try:
    graypy = importlib.import_module("graypy")  # For Graylog integration

    GRAYLOG_AVAILABLE = True
except ImportError:
    GRAYLOG_AVAILABLE = False


class LogLevel(Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


@dataclass
class LogContext:
    """Structured log context"""

    component: str = "unknown"
    request_id: str | None = None
    user_id: str | None = None
    session_id: str | None = None
    trace_id: str | None = None
    extra: dict[str, Any] | None = None

    def to_dict(self) -> dict:
        return {
            "component": self.component,
            "request_id": self.request_id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "trace_id": self.trace_id,
            **(self.extra or {}),
        }


class StructuredLogFormatter(logging.Formatter):
    """JSON formatter for structured logging"""

    def __init__(self, fmt: str | None = None, datefmt: str | None = None):
        super().__init__(fmt, datefmt)
        self.hostname = socket.gethostname()
        self.pid = os.getpid()

    def format(self, record: logging.LogRecord) -> str:
        log_dict = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "source": {
                "file": record.filename,
                "line": record.lineno,
                "function": record.funcName,
                "module": record.module,
            },
            "process": {"pid": self.pid, "hostname": self.hostname},
            "thread": {"id": record.thread, "name": record.threadName},
        }

        # Add exception info
        if record.exc_info:
            log_dict["exception"] = {
                "type": record.exc_info[0].__name__ if record.exc_info[0] else None,
                "message": str(record.exc_info[1]) if record.exc_info[1] else None,
                "traceback": traceback.format_exception(*record.exc_info),
            }

        # Add extra fields
        if hasattr(record, "context"):
            log_dict["context"] = record.context.to_dict() if isinstance(record.context, LogContext) else record.context

        # Add any custom attributes
        for key, value in record.__dict__.items():
            if key not in [
                "name",
                "msg",
                "args",
                "levelname",
                "levelno",
                "pathname",
                "filename",
                "module",
                "exc_info",
                "exc_text",
                "stack_info",
                "lineno",
                "funcName",
                "created",
                "msecs",
                "relativeCreated",
                "thread",
                "threadName",
                "processName",
                "process",
                "context",
                "getMessage",
                "message",
            ]:
                log_dict[key] = value

        return json.dumps(log_dict, default=str)


class AsyncLogHandler(logging.Handler):
    """Bounded asynchronous handler with an observable, draining stop.

    A successful stop means all accepted records were offered to the target,
    not that the target persisted them. Target handlers may handle their own
    I/O errors internally; `failed_count` only counts exceptions they raise.
    """

    def __init__(self, target_handler: logging.Handler, max_queue_size: int = 10000):
        super().__init__()
        self.target_handler = target_handler
        self.queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
        self.dropped_count = 0
        self.failed_count = 0
        self._worker_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        # Serializes accepting records against the stop decision. Separate from
        # logging.Handler's own lock and never held while the worker joins.
        self._state_lock = threading.Lock()

    def _start_locked(self) -> None:
        worker = threading.Thread(target=self._process_queue, daemon=True)
        self._worker_thread = worker
        try:
            worker.start()
        except BaseException:
            self._worker_thread = None
            raise

    def start(self):
        """Start at most one worker; a stopped handler cannot be restarted."""
        with self._state_lock:
            if self._stop_event.is_set():
                raise RuntimeError("cannot restart a stopped AsyncLogHandler")
            if self._worker_thread is None:
                self._start_locked()
            elif not self._worker_thread.is_alive():
                raise RuntimeError("AsyncLogHandler worker is not running")

    def stop(self, timeout: float = 5.0) -> bool:
        """Stop accepting and drain accepted records; False means still pending.

        A blocked target cannot be cancelled. A caller receiving False must not
        close that target and can call stop again after the target unblocks.
        """
        with self._state_lock:
            self._stop_event.set()
            # A caller may enqueue before start; do not lose those records.
            if self._worker_thread is None and not self.queue.empty():
                self._start_locked()
            worker = self._worker_thread
        if worker is not None:
            if worker is threading.current_thread():
                return False
            worker.join(timeout=timeout)
            if worker.is_alive():
                return False
        # A worker may have died unexpectedly: never call that a drained queue.
        return self.queue.unfinished_tasks == 0

    def emit(self, record: logging.LogRecord):
        """Enqueue without blocking, or account for a rejected record."""
        with self._state_lock:
            if self._stop_event.is_set():
                self.dropped_count += 1
                return
            try:
                self.queue.put_nowait(record)
            except queue.Full:
                self.dropped_count += 1

    def _process_queue(self):
        """Offer each accepted record once, even after stop is requested."""
        while True:
            if self._stop_event.is_set() and self.queue.empty():
                return
            try:
                record = self.queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                # Handler.handle applies filters and locks, but not its level.
                if record.levelno >= self.target_handler.level:
                    self.target_handler.handle(record)
            except Exception as exc:
                with self._state_lock:
                    self.failed_count += 1
                # Do not recurse into logging, and do not expose record values.
                print(f"AsyncLogHandler: target raised {type(exc).__name__}", file=sys.stderr)
            finally:
                self.queue.task_done()

    def get_stats(self) -> dict:
        """Snapshot counts; completed records are not proof of persistence."""
        with self._state_lock:
            return {
                "queue_size": self.queue.qsize(),
                "dropped_count": self.dropped_count,
                "failed_count": self.failed_count,
                "max_size": self.queue.maxsize,
                "stopping": self._stop_event.is_set(),
                "worker_alive": self._worker_thread is not None and self._worker_thread.is_alive(),
                "unfinished": self.queue.unfinished_tasks,
            }


class HOPEFXLogger:
    """
    Centralized logging manager for HOPEFX

    Features:
    - Structured JSON logging
    - Log rotation by size and time
    - Async processing to prevent blocking
    - Remote shipping (Graylog, ELK)
    - Context propagation
    - Performance metrics
    """

    _instance: Optional["HOPEFXLogger"] = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:  # pylint: disable=access-member-before-definition
            return

        with self._lock:
            if self._initialized:  # pylint: disable=access-member-before-definition
                return

            self._loggers: dict[str, logging.Logger] = {}
            self._context = threading.local()
            self._async_handlers: list[AsyncLogHandler] = []
            self._setup_lock = threading.Lock()
            self._setup_attempted = False
            self._metrics = {"logs_emitted": 0, "logs_dropped": 0, "errors": 0}

            self._initialized = True

    def setup(
        self,
        level: str = "INFO",
        log_dir: str = "logs",
        app_name: str = "hopefx",
        json_format: bool = True,
        async_mode: bool = True,
        max_bytes: int = 10 * 1024 * 1024,  # 10MB
        backup_count: int = 5,
        enable_console: bool = True,
        enable_graylog: bool = False,
        graylog_host: str | None = None,
        graylog_port: int = 12201,
    ):
        """Configure once per process; reconfiguration requires a restart.

        A failed attempt also cannot be retried safely: it may have installed
        some handlers already. Refuse rather than orphan workers, duplicate
        audit outputs, or close handlers with records still in flight.
        """
        with self._setup_lock:
            if self._setup_attempted:
                raise RuntimeError("logging setup already attempted; restart the process to reconfigure")
            self._setup_attempted = True

        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)

        # Root logger
        root_logger = logging.getLogger()
        root_logger.setLevel(getattr(logging, level.upper()))

        # Remove existing handlers
        for handler in root_logger.handlers[:]:
            root_logger.removeHandler(handler)

        # Console handler
        # On Windows the default stdout encoding is CP1252 which cannot encode
        # Unicode symbols used in log messages (e.g. checkmarks, box-drawing).
        # Reconfigure stdout to UTF-8 when possible (Python 3.7+).
        if enable_console:
            try:
                if hasattr(sys.stdout, "reconfigure"):
                    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # nosec B110  # noqa: S110
                pass
            console_handler = logging.StreamHandler(sys.stdout)
            if json_format:
                console_handler.setFormatter(StructuredLogFormatter())
            else:
                console_handler.setFormatter(
                    logging.Formatter(
                        "%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
                    )
                )

            if async_mode:
                async_console = AsyncLogHandler(console_handler)
                async_console.start()
                self._async_handlers.append(async_console)
                root_logger.addHandler(async_console)
            else:
                root_logger.addHandler(console_handler)

        # File handler with rotation
        # encoding="utf-8" is required: on Windows RotatingFileHandler otherwise
        # opens the file in the locale encoding (cp1252), which raises
        # UnicodeEncodeError on the Unicode symbols (→, —, ═, ✅) used in many
        # log messages — flooding the console with "--- Logging error ---".
        file_handler = logging.handlers.RotatingFileHandler(
            log_path / f"{app_name}.log", maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        )

        if json_format:
            file_handler.setFormatter(StructuredLogFormatter())
        else:
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s")
            )

        if async_mode:
            async_file = AsyncLogHandler(file_handler)
            async_file.start()
            self._async_handlers.append(async_file)
            root_logger.addHandler(async_file)
        else:
            root_logger.addHandler(file_handler)

        # Error log (separate file for errors)
        error_handler = logging.handlers.RotatingFileHandler(
            log_path / f"{app_name}_errors.log",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(StructuredLogFormatter())

        if async_mode:
            async_error = AsyncLogHandler(error_handler)
            async_error.start()
            self._async_handlers.append(async_error)
            root_logger.addHandler(async_error)
        else:
            root_logger.addHandler(error_handler)

        # Graylog handler
        if enable_graylog and GRAYLOG_AVAILABLE and graylog_host:
            graylog_handler = graypy.GELFUDPHandler(graylog_host, graylog_port)
            root_logger.addHandler(graylog_handler)
            logger.info("Graylog shipping enabled: %s:%s", graylog_host, graylog_port)

        # Audit log (for security events)
        audit_handler = logging.handlers.RotatingFileHandler(
            log_path / f"{app_name}_audit.log",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        audit_handler.setFormatter(StructuredLogFormatter())
        self._audit_logger = logging.getLogger("hopefx.audit")
        self._audit_logger.addHandler(audit_handler)
        self._audit_logger.setLevel(logging.INFO)

        logger.info(
            "Logging initialized: level=%s, json=%s, async=%s, dir=%s", level, json_format, async_mode, log_path
        )

    def set_context(self, context: LogContext):
        """Set logging context for current thread"""
        self._context.context = context

    def get_context(self) -> LogContext | None:
        """Get current logging context"""
        return getattr(self._context, "context", None)

    def clear_context(self):
        """Clear logging context"""
        self._context.context = None

    def get_logger(self, name: str) -> logging.Logger:
        """Get logger with context support"""
        logger = logging.getLogger(name)

        # Add context filter
        class ContextFilter(logging.Filter):
            def filter(self, record):
                context = HOPEFXLogger().get_context()
                if context:
                    record.context = context
                return True

        logger.addFilter(ContextFilter())
        return logger

    def audit(self, event: str, details: dict[str, Any]):
        """Log audit event"""
        self._audit_logger.info("AUDIT: %s", event, extra={"audit_details": details})

    def get_metrics(self) -> dict:
        """Get logging metrics"""
        metrics = self._metrics.copy()
        metrics["async_handlers"] = [handler.get_stats() for handler in self._async_handlers]
        return metrics

    def shutdown(self) -> bool:
        """Drain async handlers before closing logging; False means incomplete.

        A target stuck inside emit cannot be safely closed by logging.shutdown.
        The caller can retry after it unblocks; no timeout is treated as success.
        """
        logger.info("Shutting down logging...")
        outcomes = [handler.stop() for handler in self._async_handlers]
        if not all(outcomes):
            print("HOPEFXLogger: shutdown incomplete; async logging is still pending", file=sys.stderr)
            return False
        logging.shutdown()
        return True


# Convenience functions
def get_logger(name: str) -> logging.Logger:
    """Get logger"""
    return HOPEFXLogger().get_logger(name)


def audit(event: str, details: dict[str, Any]):
    """Log audit event"""
    HOPEFXLogger().audit(event, details)


def set_context(**kwargs):
    """Set context"""
    HOPEFXLogger().set_context(LogContext(**kwargs))


def clear_context():
    """Clear context"""
    HOPEFXLogger().clear_context()
