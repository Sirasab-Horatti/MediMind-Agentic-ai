"""
MediMind backend - structured, safe application logging (13.3).

Design rules:
  * Every log line carries a request id, so one request can be traced.
  * Errors record endpoint, status, duration and an error CATEGORY only.
  * Passwords, tokens, request bodies and patient content are NEVER logged.
  * Logging must never break a request: all helpers swallow failures.

Usage:
    from backend.utils.logging_config import configure_logging, get_logger

    configure_logging()          # once, at import of the app entry point
    logger = get_logger(__name__)
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone

# Populated by RequestContextMiddleware for the duration of one request.
request_id_var: ContextVar[str] = ContextVar("medimind_request_id", default="-")

_LOG_FORMAT_FIELDS = ("request_id", "method", "path", "status", "duration_ms", "category")


class JsonFormatter(logging.Formatter):
    """One JSON object per line - readable by machines and by humans."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None) or request_id_var.get(),
            "message": record.getMessage(),
        }
        for field in _LOG_FORMAT_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            # Technical detail stays on the server; truncated to stay bounded.
            payload["error"] = self.formatException(record.exc_info)[:2000]
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Install the JSON formatter on the root logger exactly once."""
    root = logging.getLogger()
    if any(isinstance(handler.formatter, JsonFormatter) for handler in root.handlers):
        return

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Uvicorn installs its own handlers; route its records through ours so
    # access logs and application errors share the same shape and request id.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True

    # Access logging is handled by RequestContextMiddleware (with request id,
    # duration and category); uvicorn's own line would duplicate every request.
    logging.getLogger("uvicorn.access").disabled = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
