"""Structured logging configuration that avoids leaking secrets or tokens."""

import logging
import re
import sys


_SENSITIVE_PATTERN = re.compile(
    r"(?i)(authorization|bearer|password|secret|token|api[_-]?key)\s*[:=]\s*[^\s,;]+"
)


class SecretRedactingFilter(logging.Filter):
    """Redact common credential patterns from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _SENSITIVE_PATTERN.sub(r"\1=[REDACTED]", record.msg)
        return True


def configure_logging(debug: bool = False) -> None:
    """Configure root application logger."""
    level = logging.DEBUG if debug else logging.INFO
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    handler.addFilter(SecretRedactingFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    root.addHandler(handler)

    # Quiet noisy third-party loggers
    logging.getLogger("pymongo").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
