import asyncio

import httpx
import pytest

from app.services.prometheus_metrics_client import (
    PrometheusMetricsClient,
    PrometheusQueryError,
)


def create_client(handler):
    return PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )


def test_get_active_alerts_returns_pending_and_firing_alerts():
    async def run():
        def handler(request):
            assert request.url.path == "/api/v1/alerts"

            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "alerts": [
                            {
                                "state": "firing",
                                "labels": {"alertname": "HighP99Latency"},
                            },
                            {
                                "state": "pending",
                                "labels": {"alertname": "NodeUnavailable"},
                            },
                            {
                                "state": "inactive",
                                "labels": {"alertname": "OldAlert"},
                            },
                        ]
                    },
                },
            )

        client = create_client(handler)

        result = await client.get_active_alerts()

        assert result == ["HighP99Latency", "NodeUnavailable"]

    asyncio.run(run())


def test_get_active_alerts_returns_empty_list_when_none_are_active():
    async def run():
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "alerts": [
                            {
                                "state": "inactive",
                                "labels": {"alertname": "HighP99Latency"},
                            }
                        ]
                    },
                },
            )

        client = create_client(handler)

        result = await client.get_active_alerts()

        assert result == []

    asyncio.run(run())


def test_get_active_alerts_rejects_prometheus_error():
    async def run():
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "status": "error",
                    "error": "query failed",
                },
            )

        client = create_client(handler)

        with pytest.raises(PrometheusQueryError):
            await client.get_active_alerts()

    asyncio.run(run())


def test_get_active_alerts_rejects_http_error():
    async def run():
        def handler(request):
            return httpx.Response(503)

        client = create_client(handler)

        with pytest.raises(PrometheusQueryError):
            await client.get_active_alerts()

    asyncio.run(run())


def test_get_active_alerts_rejects_invalid_response():
    async def run():
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {"alerts": None},
                },
            )

        client = create_client(handler)

        with pytest.raises(PrometheusQueryError):
            await client.get_active_alerts()

    asyncio.run(run())
