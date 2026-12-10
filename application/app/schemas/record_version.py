
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator

LEGACY_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class RecordVersion(BaseModel):
    """Logical version assigned by the authoritative Leader."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        frozen=True,
    )

    timestamp: datetime
    writer_id: str = Field(
        alias="writerId",
        min_length=1,
        max_length=128,
    )

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Record version timestamp must include a timezone.")
        return value.astimezone(UTC)

    def comparison_key(self) -> tuple[datetime, str]:
        """Return the deterministic LWW comparison key."""
        return self.timestamp, self.writer_id


def compare_versions(
    left: RecordVersion,
    right: RecordVersion,
) -> int:
    """Return 1 if left wins, -1 if right wins, or 0 if equal."""
    left_key = left.comparison_key()
    right_key = right.comparison_key()

    if left_key > right_key:
        return 1
    if left_key < right_key:
        return -1
    return 0


def legacy_record_version(counter: int) -> RecordVersion:
    """Convert an M3 numeric version into a deterministic legacy version."""
    return RecordVersion(
        timestamp=LEGACY_EPOCH + timedelta(microseconds=max(counter, 0)),
        writerId="legacy",
    )
