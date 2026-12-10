
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas.record_version import RecordVersion, compare_versions


def test_version_normalizes_timestamp_to_utc():
    version = RecordVersion(
        timestamp="2026-12-10T12:00:00+02:00",
        writerId="shard-1/replica-1",
    )

    assert version.timestamp == datetime(
        2026, 12, 10, 10, 0, tzinfo=timezone.utc
    )


def test_version_requires_timezone():
    with pytest.raises(ValidationError):
        RecordVersion(
            timestamp="2026-12-10T12:00:00",
            writerId="leader-1",
        )


def test_newer_timestamp_wins():
    older = RecordVersion(
        timestamp="2026-12-10T10:00:00Z",
        writerId="leader-1",
    )
    newer = RecordVersion(
        timestamp="2026-12-10T10:00:01Z",
        writerId="leader-1",
    )

    assert compare_versions(newer, older) == 1
    assert compare_versions(older, newer) == -1


def test_writer_id_breaks_equal_timestamp_tie():
    first = RecordVersion(
        timestamp="2026-12-10T10:00:00Z",
        writerId="leader-a",
    )
    second = RecordVersion(
        timestamp="2026-12-10T10:00:00Z",
        writerId="leader-b",
    )

    assert compare_versions(second, first) == 1


def test_equal_versions_compare_as_equal():
    version = RecordVersion(
        timestamp="2026-12-10T10:00:00Z",
        writerId="leader-a",
    )

    assert compare_versions(version, version) == 0
