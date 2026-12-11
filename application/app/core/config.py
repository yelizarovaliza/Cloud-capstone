import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    prometheus_url: str = os.getenv(
        "PROMETHEUS_URL",
        "http://prometheus:9090",
    )
    app_name: str = os.getenv("APP_NAME", "Cloud Capstone API")
    shard_registry_db_path: str = os.getenv(
        "SHARD_REGISTRY_DB_PATH",
        "data/coordinator-registry.sqlite3",
    )
    shard_image: str = os.getenv("SHARD_IMAGE", "")
    docker_network_name: str = os.getenv("DOCKER_NETWORK_NAME", "")
    shard_provisioning_token: str = os.getenv(
        "SHARD_PROVISIONING_TOKEN",
        "",
    )
    scale_up_observation_window_seconds: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_SCALE_UP_OBSERVATION_SECONDS", "300")
        )
    )
    scale_down_observation_window_seconds: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_SCALE_DOWN_OBSERVATION_SECONDS", "600")
        )
    )
    coordinator_url: str = os.getenv(
        "COORDINATOR_URL",
        "http://coordinator:8000",
    )

    scale_up_p99_threshold_ms: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_SCALE_UP_P99_THRESHOLD_MS", "1000")
        )
    )
    scale_down_p99_threshold_ms: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_SCALE_DOWN_P99_THRESHOLD_MS", "500")
        )
    )

    def __post_init__(self) -> None:
        thresholds = {
            "scale_up_p99_threshold_ms": self.scale_up_p99_threshold_ms,
            "scale_down_p99_threshold_ms": self.scale_down_p99_threshold_ms,
        }

        for name, value in thresholds.items():
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")

        observation_windows = {
            "scale_up_observation_window_seconds": (
                self.scale_up_observation_window_seconds
            ),
            "scale_down_observation_window_seconds": (
                self.scale_down_observation_window_seconds
            ),
        }

        for name, value in observation_windows.items():
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")

        if self.scale_down_p99_threshold_ms >= self.scale_up_p99_threshold_ms:
            raise ValueError(
                "Scale-down p99 threshold must be lower than scale-up threshold."
            )


settings = Settings()
