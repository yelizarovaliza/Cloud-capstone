
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    prometheus_url: str = os.getenv(
        "PROMETHEUS_URL",
        "http://prometheus:9090",
    )
    app_name: str = os.getenv("APP_NAME", "Cloud Capstone API")
    app_version: str = os.getenv("APP_VERSION", "0.1.0")
    build_identifier: str = os.getenv(
        "BUILD_IDENTIFIER",
        os.getenv("GIT_COMMIT", "unknown"),
    )
    shard_registry_db_path: str = os.getenv(
        "SHARD_REGISTRY_DB_PATH",
        "data/coordinator-registry.sqlite3",
    )
    shard_migration_registry_db_path: str = os.getenv(
        "SHARD_MIGRATION_REGISTRY_DB_PATH",
        "data/shard-migrations.sqlite3",
    )
    shard_image: str = os.getenv("SHARD_IMAGE", "")
    docker_network_name: str = os.getenv("DOCKER_NETWORK_NAME", "")
    shard_provisioning_token: str = os.getenv(
        "SHARD_PROVISIONING_TOKEN",
        "",
    )
    table_registry_db_path: str = os.getenv(
        "TABLE_REGISTRY_DB_PATH",
        "data/table-registry.sqlite3",
    )

    redis_url: str = field(
        default_factory=lambda: os.getenv(
            "REDIS_URL",
            "redis://localhost:6379/0",
        )
    )
    rate_limit_enabled: bool = field(
        default_factory=lambda: os.getenv(
            "RATE_LIMIT_ENABLED",
            "true",
        ).lower() == "true"
    )
    rate_limit_capacity: int = field(
        default_factory=lambda: int(
            os.getenv("RATE_LIMIT_CAPACITY", "20")
        )
    )
    rate_limit_refill_rate: float = field(
        default_factory=lambda: float(
            os.getenv("RATE_LIMIT_REFILL_RATE", "5")
        )
    )

    cache_enabled: bool = field(
        default_factory=lambda: os.getenv(
            "CACHE_ENABLED",
            "true",
        ).lower() == "true"
    )
    cache_ttl_seconds: int = field(
        default_factory=lambda: int(
            os.getenv("CACHE_TTL_SECONDS", "60")
        )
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
    autoscaling_cooldown_seconds: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_COOLDOWN_SECONDS", "300")
        )
    )
    autoscaling_min_shard_groups: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_MIN_SHARD_GROUPS", "1")
        )
    )
    autoscaling_max_shard_groups: int = field(
        default_factory=lambda: int(
            os.getenv("AUTOSCALING_MAX_SHARD_GROUPS", "10")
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

        if (
            isinstance(self.autoscaling_cooldown_seconds, bool)
            or not isinstance(self.autoscaling_cooldown_seconds, int)
            or self.autoscaling_cooldown_seconds <= 0
        ):
            raise ValueError("Autoscaling cooldown must be a positive integer.")

        if (
            isinstance(self.autoscaling_min_shard_groups, bool)
            or not isinstance(self.autoscaling_min_shard_groups, int)
            or self.autoscaling_min_shard_groups < 1
        ):
            raise ValueError("Minimum shard groups must be at least 1.")

        if (
            isinstance(self.autoscaling_max_shard_groups, bool)
            or not isinstance(self.autoscaling_max_shard_groups, int)
            or self.autoscaling_max_shard_groups < self.autoscaling_min_shard_groups
        ):
            raise ValueError(
                "Maximum shard groups must be greater than or equal to minimum."
            )

        if self.scale_down_p99_threshold_ms >= self.scale_up_p99_threshold_ms:
            raise ValueError(
                "Scale-down p99 threshold must be lower than scale-up threshold."
            )

        if (
            isinstance(self.rate_limit_capacity, bool)
            or self.rate_limit_capacity < 1
        ):
            raise ValueError("Rate limit capacity must be at least 1.")

        if self.rate_limit_refill_rate <= 0:
            raise ValueError("Rate limit refill rate must be positive.")

        if (
            isinstance(self.cache_ttl_seconds, bool)
            or not isinstance(self.cache_ttl_seconds, int)
            or self.cache_ttl_seconds <= 0
        ):
            raise ValueError("Cache TTL must be a positive integer.")


settings = Settings()
