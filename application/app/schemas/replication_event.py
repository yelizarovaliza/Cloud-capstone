
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReplicationEvent(BaseModel):
    """An ordered record change event produced by a Leader."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
    )

    shard_id: str = Field(
        alias="shardId",
        min_length=1,
        max_length=128,
    )
    event_id: UUID = Field(alias="eventId")
    offset: int = Field(ge=1)
    table_name: str = Field(
        alias="tableName",
        min_length=1,
    )
    partition_key: str = Field(
        alias="partitionKey",
        min_length=1,
    )
    operation: Literal["CREATE", "DELETE"]
    version: int = Field(ge=1)
    value: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_event_payload(self) -> "ReplicationEvent":
        """Ensure CREATE and DELETE events have valid payloads."""

        if self.operation == "CREATE" and self.value is None:
            raise ValueError("CREATE events must contain a record value.")

        if self.operation == "DELETE" and self.value is not None:
            raise ValueError("DELETE events must not contain a record value.")

        return self
