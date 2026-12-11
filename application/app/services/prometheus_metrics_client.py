import math

import httpx


class PrometheusQueryError(RuntimeError):
    """Raised when Prometheus cannot provide a valid query result."""


class PrometheusMetricsClient:
    def __init__(
        self,
        prometheus_url: str,
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.prometheus_url = prometheus_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def get_p99_latency_ms(
        self,
        window_seconds: int,
    ) -> float | None:
        if (
            isinstance(window_seconds, bool)
            or not isinstance(window_seconds, int)
            or window_seconds <= 0
        ):
            raise ValueError("window_seconds must be a positive integer.")

        query = (
            "histogram_quantile("
            "0.99, "
            "sum by (le) ("
            "rate(http_request_duration_seconds_bucket"
            '{service="coordinator"}'
            f"[{window_seconds}s])"
            ")"
            ")"
        )

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.get(
                    f"{self.prometheus_url}/api/v1/query",
                    params={"query": query},
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PrometheusQueryError(
                "Failed to retrieve p99 latency from Prometheus."
            ) from exc

        if payload.get("status") != "success":
            raise PrometheusQueryError(
                "Prometheus returned an unsuccessful query status."
            )

        results = payload.get("data", {}).get("result", [])

        if not results:
            return None

        try:
            raw_value = results[0]["value"][1]
            latency_seconds = float(raw_value)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise PrometheusQueryError(
                "Prometheus returned an invalid p99 result."
            ) from exc

        if not math.isfinite(latency_seconds) or latency_seconds < 0:
            raise PrometheusQueryError(
                "Prometheus returned a non-finite or negative p99 result."
            )

        return latency_seconds * 1000
