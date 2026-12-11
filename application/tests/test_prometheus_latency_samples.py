import asyncio
import time

import httpx
import pytest

from app.services.prometheus_metrics_client import (
    PrometheusMetricsClient,
    PrometheusQueryError,
)


def test_returns_p99_samples_in_milliseconds():
    end = time.time()
    start = end - 300

    values = [[start + index * 30, "0.5"] for index in range(11)]

    def handler(request):
        assert request.url.path == "/api/v1/query_range"
        assert request.url.params["step"] == "30"

        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [{"values": values}],
                },
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    samples = asyncio.run(client.get_p99_latency_samples(300))

    assert samples == [500.0] * 11


def test_returns_none_when_prometheus_has_no_samples():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": []},
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    assert asyncio.run(client.get_p99_latency_samples(300)) is None


def test_returns_none_when_sample_coverage_is_insufficient():
    end = time.time()
    values = [
        [end - 60, "0.5"],
        [end - 30, "0.5"],
        [end, "0.5"],
    ]

    def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [{"values": values}],
                },
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    assert asyncio.run(client.get_p99_latency_samples(300)) is None


@pytest.mark.parametrize("value", ["NaN", "inf", "-0.1"])
def test_rejects_invalid_p99_sample_values(value):
    end = time.time()
    start = end - 300
    values = [[start + index * 30, value] for index in range(11)]

    def handler(request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [{"values": values}],
                },
            },
        )

    client = PrometheusMetricsClient(
        "http://prometheus:9090",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(PrometheusQueryError):
        asyncio.run(client.get_p99_latency_samples(300))
