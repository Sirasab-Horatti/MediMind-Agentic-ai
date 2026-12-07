"""
MediMind backend - request context middleware (13.3).

Assigns a request id, measures duration and emits one structured log line
per request. The id is echoed in the ``X-Request-ID`` response header so a
user-reported failure can be matched to a server log entry.

Never logs: request bodies, query strings (may contain identifiers), the
Authorization header, cookies or response content.
"""

from __future__ import annotations

import uuid
from time import perf_counter

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from backend.utils.logging_config import get_logger, request_id_var

logger = get_logger("medimind.request")

# Health probes are frequent and low-value in the log; keep them at DEBUG.
_QUIET_PATHS = ("/health", "/health/ready", "/health/version", "/ai/health")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        token = request_id_var.set(request_id)
        started = perf_counter()
        path = request.url.path

        try:
            response = await call_next(request)
        except Exception:
            # The exception handlers produce the client response; log the
            # technical failure once, with the request id attached.
            logger.exception(
                "request failed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "duration_ms": round((perf_counter() - started) * 1000, 1),
                    "category": "unhandled",
                },
            )
            raise
        else:
            duration_ms = round((perf_counter() - started) * 1000, 1)
            response.headers["X-Request-ID"] = request_id
            logger.log(
                _level_for(path, response.status_code),
                "request completed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                    "category": _category(response.status_code),
                },
            )
            return response
        finally:
            request_id_var.reset(token)


def _level_for(path: str, status_code: int) -> int:
    import logging

    if path.startswith(_QUIET_PATHS) and status_code < 400:
        return logging.DEBUG
    if status_code >= 500:
        return logging.ERROR
    return logging.INFO


def _category(status_code: int) -> str:
    if status_code < 400:
        return "success"
    if status_code == 401:
        return "auth"
    if status_code == 403:
        return "forbidden"
    if status_code == 404:
        return "not_found"
    if status_code == 422:
        return "validation"
    if status_code == 429:
        return "rate_limited"
    if status_code >= 500:
        return "server_error"
    return "client_error"
