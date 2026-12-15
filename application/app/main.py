
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from app.api.routes.health import router as health_router
from app.api.routes.operations import router as operations_router
from app.api.routes.records import router as records_router
from app.api.routes.shards import router as shards_router
from app.api.routes.tables import router as tables_router
from app.core.config import settings
from app.observability.logging import install_request_logging
from app.observability.metrics import install_metrics
from app.services.shard_lifecycle_service import (
    run_shard_readiness_worker,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage Redis and background shard readiness reconciliation."""

    redis_client = None
    readiness_worker = None

    try:
        if settings.rate_limit_enabled:
            redis_client = Redis.from_url(
                settings.redis_url,
                decode_responses=True,
            )
            await redis_client.ping()

        app.state.redis = redis_client

        readiness_worker = asyncio.create_task(
            run_shard_readiness_worker(),
            name="shard-readiness-worker",
        )

        yield
    finally:
        if readiness_worker is not None:
            readiness_worker.cancel()

            try:
                await readiness_worker
            except asyncio.CancelledError:
                pass

        if redis_client is not None:
            await redis_client.aclose()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="A lightweight distributed key-value store.",
    lifespan=lifespan,
)

install_metrics(app, service="coordinator")
install_request_logging(app, service="coordinator")


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Return validation errors using RFC 7807 format."""

    return JSONResponse(
        status_code=400,
        media_type="application/problem+json",
        content={
            "type": "about:blank",
            "title": "Invalid request",
            "status": 400,
            "detail": "The request does not match the API contract.",
        },
    )


app.include_router(health_router)
app.include_router(tables_router)
app.include_router(records_router)
app.include_router(shards_router)
app.include_router(operations_router)


def custom_openapi() -> dict:
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        openapi_version="3.1.0",
    )

    for path_item in openapi_schema["paths"].values():
        for operation in path_item.values():
            if isinstance(operation, dict):
                operation.get("responses", {}).pop("422", None)

    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi
