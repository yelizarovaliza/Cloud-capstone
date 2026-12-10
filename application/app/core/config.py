import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "Cloud Capstone API")
    shard_registry_db_path: str = os.getenv(
        "SHARD_REGISTRY_DB_PATH",
        "data/coordinator-registry.sqlite3",
    )


settings = Settings()
