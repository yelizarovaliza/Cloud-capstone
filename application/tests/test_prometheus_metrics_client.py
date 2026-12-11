import asyncio

import httpx
import pytest

from app.services.prometheus_metrics_client import (
    PrometheusMetricsClient,
    PrometheusQueryError,
)


def test_get_p99_latency_returns_milliseconds():
    async def handler(request):
        assert request.url.path == "/api/v1/query"
        assert 'service="coordinator"' in request.url.params["query"]
        assert "[300s]" in request.url.params["query"]

        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": [{"value": [1234567890, "0.75"]}]},
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(client.get_p99_latency_ms(300))

    assert result == 750.0


def test_get_p99_latency_returns_none_when_no_data():
    async def handler(request):
        return httpx.Response(
            200,
            json={"status": "success", "data": {"result": []}},
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(client.get_p99_latency_ms(300))

    assert result is None


def test_get_p99_latency_raises_on_prometheus_error():
    async def handler(request):
        return httpx.Response(
            200,
            json={"status": "error", "error": "query failed"},
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PrometheusQueryError):
        asyncio.run(client.get_p99_latency_ms(300))


def test_get_p99_latency_raises_on_http_error():
    async def handler(request):
        return httpx.Response(503)

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PrometheusQueryError):
        asyncio.run(client.get_p99_latency_ms(300))


def test_get_p99_latency_raises_on_invalid_json():
    async def handler(request):
        return httpx.Response(200, content=b"{invalid json")

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PrometheusQueryError):
        asyncio.run(client.get_p99_latency_ms(300))


def test_get_p99_latency_raises_on_invalid_response_shape():
    async def handler(request):
        return httpx.Response(
            200,
            json={"status": "success", "data": []},
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PrometheusQueryError):
        asyncio.run(client.get_p99_latency_ms(300))


@pytest.mark.parametrize("raw_value", ["NaN", "Infinity", "-Infinity", "-0.1"])
def test_get_p99_latency_raises_on_non_finite_or_negative_value(raw_value):
    async def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": [{"value": [1234567890, raw_value]}]},
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(
        PrometheusQueryError,
        match="invalid p99 latency value",
    ):
        asyncio.run(client.get_p99_latency_ms(300))


@pytest.mark.parametrize("raw_value", [True, None, {}])
def test_get_p99_latency_raises_on_non_numeric_value(raw_value):
    async def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": [{"value": [1234567890, raw_value]}]},
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PrometheusQueryError, match="invalid p99 result"):
        asyncio.run(client.get_p99_latency_ms(300))


@pytest.mark.parametrize("window", [0, -1, True])
def test_get_p99_latency_rejects_invalid_window(window):
    client = PrometheusMetricsClient("http://prometheus:9090")

    with pytest.raises(ValueError, match="positive integer"):
        asyncio.run(client.get_p99_latency_ms(window))
