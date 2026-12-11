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


def test_autoscaling_cooldown_has_default_and_environment_override(monkeypatch):
    assert Settings().autoscaling_cooldown_seconds == 300

    monkeypatch.setenv("AUTOSCALING_COOLDOWN_SECONDS", "45")

    assert Settings().autoscaling_cooldown_seconds == 45


@pytest.mark.parametrize("value", [0, -1, True])
def test_autoscaling_cooldown_must_be_a_positive_integer(value):
    with pytest.raises(ValueError, match="Autoscaling cooldown"):
        Settings(autoscaling_cooldown_seconds=value)


def test_autoscaling_group_limits_have_defaults_and_environment_overrides(
    monkeypatch,
):
    defaults = Settings()
    assert defaults.autoscaling_min_shard_groups == 1
    assert defaults.autoscaling_max_shard_groups == 10

    monkeypatch.setenv("AUTOSCALING_MIN_SHARD_GROUPS", "2")
    monkeypatch.setenv("AUTOSCALING_MAX_SHARD_GROUPS", "8")

    config = Settings()
    assert config.autoscaling_min_shard_groups == 2
    assert config.autoscaling_max_shard_groups == 8


@pytest.mark.parametrize("minimum", [0, -1, True])
def test_autoscaling_minimum_group_count_must_be_at_least_one(minimum):
    with pytest.raises(ValueError, match="Minimum shard groups"):
        Settings(autoscaling_min_shard_groups=minimum)


@pytest.mark.parametrize(("minimum", "maximum"), [(2, 1), (2, 2.5), (1, True)])
def test_autoscaling_maximum_group_count_must_not_be_below_minimum(
    minimum,
    maximum,
):
    with pytest.raises(ValueError, match="Maximum shard groups"):
        Settings(
            autoscaling_min_shard_groups=minimum,
            autoscaling_max_shard_groups=maximum,
        )
