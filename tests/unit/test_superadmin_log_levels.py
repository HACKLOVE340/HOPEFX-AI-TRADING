import asyncio
import logging

from api.auth import TokenPayload
from api.superadmin.logs import get_log_levels


def test_log_levels_include_inherited_effective_logger_levels() -> None:
    logger_name = "test.superadmin.effective-level"
    test_logger = logging.getLogger(logger_name)
    test_logger.setLevel(logging.NOTSET)

    levels = asyncio.run(get_log_levels(user=TokenPayload(sub="admin-1", role="superadmin")))

    assert levels[logger_name] == logging.getLevelName(test_logger.getEffectiveLevel())
