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

        if not isinstance(payload, dict):
            raise PrometheusQueryError("Prometheus returned an invalid query response.")

        if payload.get("status") != "success":
            raise PrometheusQueryError(
                "Prometheus returned an unsuccessful query status."
            )

        data = payload.get("data", {})
        if not isinstance(data, dict):
            raise PrometheusQueryError("Prometheus returned an invalid p99 result.")

        results = data.get("result", [])
        if results is None:
            return None

        if not isinstance(results, list):
            raise PrometheusQueryError("Prometheus returned an invalid p99 result.")

        if not results:
            return None

        try:
            raw_value = results[0]["value"][1]
            if isinstance(raw_value, bool) or not isinstance(
                raw_value,
                (int, float, str),
            ):
                raise TypeError("p99 latency must be numeric.")
            latency_seconds = float(raw_value)
        except (KeyError, IndexError, OverflowError, TypeError, ValueError) as exc:
            raise PrometheusQueryError(
                "Prometheus returned an invalid p99 result."
            ) from exc

        if not math.isfinite(latency_seconds) or latency_seconds < 0:
            raise PrometheusQueryError(
                "Prometheus returned an invalid p99 latency value."
            )

        return latency_seconds * 1000

    async def get_active_alerts(self) -> list[str]:
        """Return names of pending and firing Prometheus alerts."""
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.get(f"{self.prometheus_url}/api/v1/alerts")
                response.raise_for_status()

            payload = response.json()

        except (httpx.HTTPError, ValueError) as exc:
            raise PrometheusQueryError(
                "Could not retrieve active Prometheus alerts."
            ) from exc

        if payload.get("status") != "success":
            raise PrometheusQueryError(
                "Prometheus returned an unsuccessful alerts response."
            )

        alerts = payload.get("data", {}).get("alerts")

        if not isinstance(alerts, list):
            raise PrometheusQueryError(
                "Prometheus returned an invalid alerts response."
            )

        active_alert_names = {
            alert["labels"]["alertname"]
            for alert in alerts
            if isinstance(alert, dict)
            and alert.get("state") in {"pending", "firing"}
            and isinstance(alert.get("labels"), dict)
            and isinstance(alert["labels"].get("alertname"), str)
            and alert["labels"]["alertname"]
        }

        return sorted(active_alert_names)

    async def get_p99_latency_samples(
        self,
        observation_window_seconds: int,
    ) -> list[float] | None:
        """Return p99 samples covering the full observation window."""
        import time

        if (
            isinstance(observation_window_seconds, bool)
            or not isinstance(observation_window_seconds, int)
            or observation_window_seconds <= 0
        ):
            raise ValueError("Observation window must be positive.")

        step_seconds = 30
        end = time.time()
        start = end - observation_window_seconds

        query = (
            "histogram_quantile(0.99, "
            "sum by (le) (rate("
            "http_request_duration_seconds_bucket"
            '{service="coordinator"}[1m])))'
        )

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.get(
                    f"{self.prometheus_url}/api/v1/query_range",
                    params={
                        "query": query,
                        "start": start,
                        "end": end,
                        "step": step_seconds,
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PrometheusQueryError(
                "Could not retrieve p99 latency samples."
            ) from exc

        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise PrometheusQueryError(
                "Prometheus returned an unsuccessful range query."
            )

        data = payload.get("data")
        if not isinstance(data, dict):
            raise PrometheusQueryError("Prometheus returned an invalid range query.")

        results = data.get("result")

        if not isinstance(results, list):
            raise PrometheusQueryError("Prometheus returned an invalid range query.")

        if not results:
            return None

        if len(results) != 1 or not isinstance(results[0], dict):
            raise PrometheusQueryError(
                "Prometheus returned an unexpected number of p99 series."
            )

        values = results[0].get("values")

        if not isinstance(values, list):
            raise PrometheusQueryError("Prometheus returned invalid p99 samples.")

        samples = []
        timestamps = []

        for item in values:
            if not isinstance(item, list) or len(item) != 2:
                raise PrometheusQueryError(
                    "Prometheus returned a malformed p99 sample."
                )

            try:
                if isinstance(item[0], bool) or isinstance(item[1], bool):
                    raise TypeError("p99 sample values must be numeric.")
                timestamp = float(item[0])
                value = float(item[1])
            except (OverflowError, TypeError, ValueError) as exc:
                raise PrometheusQueryError(
                    "Prometheus returned a non-numeric p99 sample."
                ) from exc

            if not (math.isfinite(timestamp) and math.isfinite(value) and value >= 0):
                raise PrometheusQueryError("Prometheus returned an invalid p99 sample.")

            if timestamps and timestamp <= timestamps[-1]:
                raise PrometheusQueryError("Prometheus returned unordered p99 samples.")

            timestamps.append(timestamp)
            samples.append(value * 1000)

        minimum_samples = max(
            2,
            int(observation_window_seconds / step_seconds * 0.8),
        )
        minimum_coverage = observation_window_seconds - step_seconds

        if (
            len(samples) < minimum_samples
            or timestamps[-1] - timestamps[0] < minimum_coverage
        ):
            return None

        return samples
