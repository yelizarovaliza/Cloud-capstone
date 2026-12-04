from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    """Public representation of a stored record."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    table_name: str = Field(alias="tableName")
    partition_key: str = Field(alias="partitionKey")
    value: dict[str, Any]


class ReplicaRecordState(BaseModel):
    """Versioned record state returned by an individual replica."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    table_name: str = Field(alias="tableName")
    partition_key: str = Field(alias="partitionKey")
    version: int = Field(ge=0)
    deleted: bool
    value: dict[str, Any] | None

    @model_validator(mode="after")
    def validate_state(self) -> "ReplicaRecordState":
        if self.deleted and self.value is not None:
            raise ValueError("Deleted replica states must not contain a value.")
        if self.version > 0 and not self.deleted and self.value is None:
            raise ValueError("Live replica states must contain a value.")
        if self.version == 0 and self.deleted:
            raise ValueError("A replica state cannot be deleted at version zero.")
        return self


class ExistsResult(BaseModel):
    """Result of a record existence check."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    table_name: str = Field(alias="tableName")
    partition_key: str = Field(alias="partitionKey")
    exists: bool
