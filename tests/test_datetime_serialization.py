"""Tests for UTCDateTime: naive-UTC datetimes must serialize with an explicit
`+00:00` offset so the Angular client's `new Date(iso)` doesn't misread them as local time."""

from datetime import UTC, datetime, timedelta, timezone

from jae.api.schemas.discovery import ImportRunSchema
from jae.api.schemas.fields import UTCDateTime


def test_import_run_schema_serializes_naive_datetime_with_utc_offset() -> None:
    naive = datetime(2026, 7, 23, 18, 42, 6)
    dumped = ImportRunSchema().dump(
        {"id": 1, "started_at": naive, "finished_at": None, "status": "running", "sources": []}
    )

    started_at = dumped["started_at"]
    assert started_at is not None
    assert "+00:00" in started_at  # carries an explicit UTC offset, not offset-less

    # Round-trips to the same instant as the naive value interpreted as UTC.
    assert datetime.fromisoformat(started_at) == naive.replace(tzinfo=UTC)


def test_utc_datetime_field_treats_naive_value_as_utc_on_serialize() -> None:
    naive = datetime(2026, 7, 23, 18, 42, 6, 743162)
    dumped = UTCDateTime()._serialize(naive, "created_at", object())

    assert dumped is not None
    assert dumped.endswith("+00:00")
    assert datetime.fromisoformat(dumped) == naive.replace(tzinfo=UTC)


def test_utc_datetime_field_leaves_aware_value_untouched_on_serialize() -> None:
    est = timezone(timedelta(hours=-5))
    aware = datetime(2026, 7, 23, 13, 42, 6, tzinfo=est)
    dumped = UTCDateTime()._serialize(aware, "created_at", object())

    assert dumped is not None
    assert datetime.fromisoformat(dumped) == aware
