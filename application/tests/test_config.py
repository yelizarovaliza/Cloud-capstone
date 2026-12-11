import pytest

from app.core.config import Settings


def test_autoscaling_thresholds_have_valid_defaults():
    config = Settings()

    assert config.scale_up_p99_threshold_ms == 1000
    assert config.scale_down_p99_threshold_ms == 500


def test_autoscaling_thresholds_can_be_configured_from_environment(
    monkeypatch,
):
    monkeypatch.setenv("AUTOSCALING_SCALE_UP_P99_THRESHOLD_MS", "1500")
    monkeypatch.setenv("AUTOSCALING_SCALE_DOWN_P99_THRESHOLD_MS", "750")

    config = Settings()

    assert config.scale_up_p99_threshold_ms == 1500
    assert config.scale_down_p99_threshold_ms == 750


@pytest.mark.parametrize(
    "field_name",
    [
        "scale_up_p99_threshold_ms",
        "scale_down_p99_threshold_ms",
    ],
)
@pytest.mark.parametrize("value", [0, -1, True])
def test_autoscaling_thresholds_must_be_positive_integers(
    field_name,
    value,
):
    with pytest.raises(ValueError, match="positive integer"):
        Settings(**{field_name: value})


@pytest.mark.parametrize(
    ("scale_up", "scale_down"),
    [
        (500, 500),
        (500, 600),
        (1000, 1000),
    ],
)
def test_scale_down_threshold_must_be_lower_than_scale_up(
    scale_up,
    scale_down,
):
    with pytest.raises(
        ValueError,
        match="Scale-down p99 threshold must be lower",
    ):
        Settings(
            scale_up_p99_threshold_ms=scale_up,
            scale_down_p99_threshold_ms=scale_down,
        )


def test_autoscaling_thresholds_reject_non_numeric_environment_values(
    monkeypatch,
):
    monkeypatch.setenv("AUTOSCALING_SCALE_UP_P99_THRESHOLD_MS", "invalid")

    with pytest.raises(ValueError):
        Settings()


def test_observation_windows_have_valid_defaults():
    config = Settings()

    assert config.scale_up_observation_window_seconds == 300
    assert config.scale_down_observation_window_seconds == 600


def test_observation_windows_can_be_configured_from_environment(
    monkeypatch,
):
    monkeypatch.setenv("AUTOSCALING_SCALE_UP_OBSERVATION_SECONDS", "120")
    monkeypatch.setenv("AUTOSCALING_SCALE_DOWN_OBSERVATION_SECONDS", "900")

    config = Settings()

    assert config.scale_up_observation_window_seconds == 120
    assert config.scale_down_observation_window_seconds == 900


@pytest.mark.parametrize(
    "field_name",
    [
        "scale_up_observation_window_seconds",
        "scale_down_observation_window_seconds",
    ],
)
@pytest.mark.parametrize("value", [0, -1, True])
def test_observation_windows_must_be_positive_integers(
    field_name,
    value,
):
    with pytest.raises(ValueError, match="positive integer"):
        Settings(**{field_name: value})


def test_observation_windows_reject_non_numeric_environment_values(
    monkeypatch,
):
    monkeypatch.setenv("AUTOSCALING_SCALE_UP_OBSERVATION_SECONDS", "invalid")

    with pytest.raises(ValueError):
        Settings()
