"""Shared custom marshmallow fields for the JAE API schemas.
`UTCDateTime` fixes naive-UTC datetimes (SQLite strips tzinfo) so serialized
timestamps always carry an explicit `+00:00` offset for the Angular client."""

from datetime import UTC, datetime

from marshmallow import fields


class UTCDateTime(fields.DateTime):
    """Like fields.DateTime, but treats a naive datetime as UTC on serialize
    so the output always carries an explicit UTC offset."""

    def _serialize(
        self, value: datetime | None, attr: str | None, obj: object, **kwargs: object
    ) -> str | float | None:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return super()._serialize(value, attr, obj, **kwargs)
