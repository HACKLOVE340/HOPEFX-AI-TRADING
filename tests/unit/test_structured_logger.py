from __future__ import annotations

import logging

from utils.logger import Logger


def test_logger_class_configuration_is_declared_and_applied(tmp_path) -> None:
    Logger._loggers.clear()
    Logger._configured = False
    Logger.configure(log_dir=str(tmp_path), log_level="DEBUG", json_output=False)

    logger = Logger.get_logger("test.structured_logger")
    try:
        assert Logger._json_output is False
        assert Logger._log_level == logging.DEBUG
        assert Logger._log_dir == str(tmp_path)
        assert logger.level == logging.DEBUG
        assert len(logger.handlers) == 2
    finally:
        for handler in logger.handlers:
            handler.close()
            logger.removeHandler(handler)
        Logger._loggers.clear()
        Logger._configured = False
