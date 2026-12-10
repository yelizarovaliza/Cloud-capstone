from typing import Any

from pydantic import BaseModel, ConfigDict, Field

TABLE_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_-]*$"


class RecordKeyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str = Field(
        min_length=1,
        max_length=128,
        pattern=TABLE_NAME_PATTERN,
    )
    partition_key: str = Field(
        min_length=1,
        max_length=1024,
        alias="partitionKey",
    )


class CreateRecordInput(RecordKeyInput):
    content: dict[str, Any]


class DeleteRecordInput(RecordKeyInput):
    confirm: bool
