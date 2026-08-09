"""Application-wide logging configuration.

Sets up a console handler (human friendly) and a rotating file handler
(machine friendly, kept for auditing crawl/scheduler runs) exactly once per
process.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys

from app.config import get_settings

_CONFIGURED = False


def configure_logging() -> None:
    """Idempotently configure the root logger for the whole application."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    fmt = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    formatter = logging.Formatter(fmt)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    file_handler = logging.handlers.RotatingFileHandler(
        settings.log_dir / "fk_crawler.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # Quiet down noisy third-party loggers unless we're debugging.
    if level > logging.DEBUG:
        for noisy in ("httpx", "httpcore", "apscheduler", "pymongo"):
            logging.getLogger(noisy).setLevel(logging.WARNING)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)
