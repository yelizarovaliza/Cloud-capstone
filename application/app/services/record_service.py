
from collections.abc import Iterator
from contextlib import contextmanager
from threading import RLock
from typing import Protocol

from app.schemas.record_response import Record
from app.services.cache_service import RecordCache
from app.services.record_errors import (
    RecordAlreadyExistsError,
    ShardUnavailableError,
)
from app.services.routing_record_backend import RoutingRecordBackend

__all__ = ["RecordAlreadyExistsError"]


class RecordBackend(Protocol):
    """Interface for record storage and Shard routing."""

    def create(
        self,
        table_name: str,
        partition_key: str,
        value: dict,
    ) -> Record: ...

    def read(
        self,
        table_name: str,
        partition_key: str,
    ) -> Record | None: ...

    def exists(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool: ...

    def delete(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool: ...


class RecordService:
    """Coordinator-facing service for record operations."""

    def __init__(
        self,
        backend: RecordBackend,
        cache: RecordCache | None = None,
    ):
        self.backend = backend
        self.cache = cache
        self._write_lock = RLock()

    @contextmanager
    def pause_writes(self) -> Iterator[None]:
        """Block record writes while the final migration phase is running."""
        with self._write_lock:
            yield

    def create(
        self,
        table_name: str,
        partition_key: str,
        value: dict,
    ) -> Record:
        with self._write_lock:
            record = self.backend.create(
                table_name,
                partition_key,
                value,
            )

            if self.cache is not None:
                self.cache.invalidate(table_name, partition_key)

            return record

    def read(
        self,
        table_name: str,
        partition_key: str,
    ) -> Record | None:
        if self.cache is not None:
            cached_record = self.cache.get(
                table_name,
                partition_key,
            )
            if cached_record is not None:
                return cached_record

        record = self.backend.read(
            table_name,
            partition_key,
        )

        if record is not None and self.cache is not None:
            self.cache.set(record)

        return record

    def exists(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        return self.backend.exists(
            table_name,
            partition_key,
        )

    def delete(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        with self._write_lock:
            deleted = self.backend.delete(
                table_name,
                partition_key,
            )

            if self.cache is not None:
                self.cache.invalidate(table_name, partition_key)

            return deleted


class UnavailableRecordBackend:
    """Backend that simulates an unavailable Shard."""

    @staticmethod
    def _raise_unavailable() -> None:
        raise ShardUnavailableError("No Shard is currently available.")

    def create(
        self,
        table_name: str,
        partition_key: str,
        value: dict,
    ) -> Record:
        self._raise_unavailable()

    def read(
        self,
        table_name: str,
        partition_key: str,
    ) -> Record | None:
        self._raise_unavailable()

    def exists(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        self._raise_unavailable()

    def delete(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        self._raise_unavailable()


# Use real Shard routing instead of the previous unavailable placeholder.
record_service = RecordService(RoutingRecordBackend())
