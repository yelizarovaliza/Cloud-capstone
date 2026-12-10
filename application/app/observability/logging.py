import json
import logging
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from fastapi import FastAPI, Request

trace_id_context: ContextVar[str | None] = ContextVar(
    "trace_id",
    default=None,
)


class JsonFormatter(logging.Formatter):
    """Format application logs as structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for field in (
            "event",
            "service",
            "trace_id",
            "method",
            "path",
            "status_code",
            "duration_ms",
        ):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload)


def configure_logging() -> None:
    """Configure the application logger to emit JSON records."""

    logger = logging.getLogger("cloud_capstone")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)


def install_request_logging(app: FastAPI, service: str) -> None:
    """Log each HTTP request and attach a trace ID to its response."""

    configure_logging()
    logger = logging.getLogger("cloud_capstone")

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        if request.url.path.rstrip("/") == "/metrics":
            return await call_next(request)
        incoming_trace_id = request.headers.get("X-Trace-ID")
        try:
            trace_id = str(uuid.UUID(incoming_trace_id))
        except (ValueError, TypeError):
            trace_id = str(uuid.uuid4())

        request.state.trace_id = trace_id
        token = trace_id_context.set(trace_id)
        started_at = time.perf_counter()
        status_code = 500

        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Trace-ID"] = trace_id
            return response
        finally:
            duration_ms = round(
                (time.perf_counter() - started_at) * 1000,
                3,
            )

            logger.info(
                "HTTP request completed",
                extra={
                    "event": "http_request",
                    "service": service,
                    "trace_id": trace_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            trace_id_context.reset(token)