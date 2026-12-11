import json
import logging
import os
import time
import uuid
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

from starlette.requests import Request

trace_id_context: ContextVar[str | None] = ContextVar(
    "trace_id",
    default=None,
)


class JsonFormatter(logging.Formatter):
    """Format application log records as JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ",
                time.gmtime(getattr(record, "created", time.time())),
            ),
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
            "details",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    """Configure the process logger used by application services."""


def install_request_logging(app, service: str) -> None:
    """Install JSON HTTP request logging middleware."""

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        trace_id = request.headers.get("X-Trace-ID")
        if not trace_id:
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
            duration_ms = (time.perf_counter() - started_at) * 1000
            logger = logging.getLogger("cloud_capstone.http")
            extra = {
                "event": "http_request",
                "service": service,
                "trace_id": trace_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": round(duration_ms, 3),
            }
            logger.info(
                "HTTP request completed",
                extra=extra,
            )
            trace_id_context.reset(token)


def configure_operations_agent_logging() -> logging.Logger:
    """Configure a rotating JSON file logger for Operations Agent."""

    log_path = Path(
        os.getenv(
            "OPS_AGENT_LOG_PATH",
            "logs/operations-agent.log",
        )
    )

    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("cloud_capstone.operations_agent")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)

    return logger
