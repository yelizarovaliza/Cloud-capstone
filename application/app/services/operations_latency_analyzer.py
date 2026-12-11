import math


class OperationsLatencyAnalyzer:
    """Detects sustained high and low p99 latency."""

    @staticmethod
    def is_sustained_high(
        samples: list[float] | None,
        threshold_ms: float,
    ) -> bool | None:
        if samples is None or len(samples) < 2:
            return None

        if not math.isfinite(threshold_ms) or threshold_ms <= 0:
            raise ValueError("Threshold must be a positive finite number.")

        if any(
            not isinstance(sample, (int, float))
            or isinstance(sample, bool)
            or not math.isfinite(sample)
            or sample < 0
            for sample in samples
        ):
            return None

        return all(sample >= threshold_ms for sample in samples)

    @staticmethod
    def is_sustained_low(
        samples: list[float] | None,
        threshold_ms: float,
    ) -> bool | None:
        if samples is None or len(samples) < 2:
            return None

        if not math.isfinite(threshold_ms) or threshold_ms <= 0:
            raise ValueError("Threshold must be a positive finite number.")

        if any(
            not isinstance(sample, (int, float))
            or isinstance(sample, bool)
            or not math.isfinite(sample)
            or sample < 0
            for sample in samples
        ):
            return None

        return all(sample <= threshold_ms for sample in samples)
