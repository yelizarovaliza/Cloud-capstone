import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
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
    coordinator_url: str = os.getenv(
        "COORDINATOR_URL",
        "http://coordinator:8000",
    )


settings = Settings()
