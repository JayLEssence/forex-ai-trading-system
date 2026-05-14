from __future__ import annotations

import logging
import sys
from pathlib import Path

from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


def setup_logging():
    logger.remove()

    log_format = settings.log_format.value
    log_level = settings.log_level.upper()

    use_json = log_format == "json"

    logger.add(sys.stdout, level=log_level, colorize=True, serialize=use_json)

    log_file_path = Path(settings.log_file)
    try:
        log_file_path.parent.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        log_file_path = Path("logs/system.log")
        log_file_path.parent.mkdir(parents=True, exist_ok=True)

    logger.add(str(log_file_path), level=log_level, serialize=use_json,
               rotation=f"{settings.log_max_size_mb} MB",
               retention=f"{settings.log_retention_days} days", compression="gz")

    logger.add("logs/errors.log", level="ERROR", serialize=use_json,
               rotation="50 MB", retention="30 days", compression="gz")

    class InterceptHandler(logging.Handler):
        def emit(self, record: logging.LogRecord):
            try:
                level = logger.level(record.levelname).name
            except ValueError:
                level = record.levelno
            frame, depth = logging.currentframe(), 2
            while frame.f_code.co_filename == logging.__file__:
                frame = frame.f_back
                depth += 1
            logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())

    logging.basicConfig(handlers=[InterceptHandler()], level=logging.WARNING, force=True)

    for lib in ["httpx", "urllib3", "asyncio", "aiohttp"]:
        logging.getLogger(lib).setLevel(logging.WARNING)

    logger.info("Logging configured: level={}, format={}", log_level, log_format)
