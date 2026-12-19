"""
Structured rotating logger for ATENA.
Writes system events to data/atena.log with 5 MB rotation and 3 backup files.
"""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_SECRET_PATTERNS = (
    re.compile(r"(api[_-]?key\s*[:=]\s*)['\"]?[\w\-]{12,}", re.IGNORECASE),
    re.compile(r"(password\s*[:=]\s*)['\"]?\S+", re.IGNORECASE),
    re.compile(r"(Bearer\s+)[\w\-\.]+", re.IGNORECASE),
    re.compile(r"(key=)[\w\-]{12,}", re.IGNORECASE),
)


def redact_secrets(text: str) -> str:
    """Mask potential API keys, bearer tokens, or passwords before logging errors."""
    sanitized = str(text)
    for pattern in _SECRET_PATTERNS:
        sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
    return sanitized

_logger_instance: logging.Logger | None = None


def get_logger(module_name: str = "ATENA") -> logging.Logger:
    global _logger_instance
    if _logger_instance is not None:
        return _logger_instance.getChild(module_name)

    logger = logging.getLogger("ATENA")
    logger.setLevel(logging.INFO)

    log_dir = Path(__file__).resolve().parent.parent.parent / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "atena.log"

    handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)

    if not logger.handlers:
        logger.addHandler(handler)
        logger.addHandler(stream_handler)

    _logger_instance = logger
    return logger.getChild(module_name)
