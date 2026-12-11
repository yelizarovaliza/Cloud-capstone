import pytest

from app.services.operations_latency_analyzer import OperationsLatencyAnalyzer


def test_detects_sustained_high_latency():
    assert (
        OperationsLatencyAnalyzer.is_sustained_high(
            [1200, 1300, 1500, 1400],
            1000,
        )
        is True
    )


def test_high_latency_is_not_sustained_if_one_sample_is_low():
    assert (
        OperationsLatencyAnalyzer.is_sustained_high(
            [1200, 1300, 900, 1400],
            1000,
        )
        is False
    )


def test_detects_sustained_low_latency():
    assert (
        OperationsLatencyAnalyzer.is_sustained_low(
            [300, 400, 450, 350],
            500,
        )
        is True
    )


def test_low_latency_is_not_sustained_if_one_sample_is_high():
    assert (
        OperationsLatencyAnalyzer.is_sustained_low(
            [300, 400, 600, 350],
            500,
        )
        is False
    )


def test_insufficient_samples_return_none():
    assert OperationsLatencyAnalyzer.is_sustained_high(None, 1000) is None
    assert OperationsLatencyAnalyzer.is_sustained_low([300], 500) is None


def test_invalid_sample_returns_none():
    assert (
        OperationsLatencyAnalyzer.is_sustained_high(
            [1200, float("nan")],
            1000,
        )
        is None
    )


def test_invalid_threshold_is_rejected():
    with pytest.raises(ValueError):
        OperationsLatencyAnalyzer.is_sustained_high([1200, 1300], 0)

    with pytest.raises(ValueError):
        OperationsLatencyAnalyzer.is_sustained_low([300, 400], -1)
