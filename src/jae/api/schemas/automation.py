"""Marshmallow schemas for the Phase 5a automation API: budget GET/PUT, schedule GET/PUT
(validated run_times/timezone), and the spend-status dashboard summary.
"""

import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from marshmallow import Schema, ValidationError, fields, validate

from jae.api.schemas.fields import UTCDateTime

_HHMM = re.compile(r"^\d{2}:\d{2}$")


def _valid_run_times(values: list[str]) -> None:
    for value in values:
        if not _HHMM.fullmatch(value):
            raise ValidationError(f"Invalid run time {value!r}; expected HH:MM.")
        hour, minute = int(value[:2]), int(value[3:])
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValidationError(f"Invalid run time {value!r}; expected HH:MM.")


def _valid_timezone(value: str) -> None:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise ValidationError(f"Unknown timezone {value!r}.") from exc


class BudgetSchema(Schema):
    monthly_budget_usd = fields.Float()
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer()
    updated_at = UTCDateTime(dump_only=True)


class BudgetUpdateSchema(Schema):
    monthly_budget_usd = fields.Float(validate=validate.Range(min=0))
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer(validate=validate.Range(min=1, max=100))


class ScheduleSchema(Schema):
    enabled = fields.Boolean()
    run_times = fields.List(fields.String())
    timezone = fields.String()
    last_run_at = UTCDateTime(dump_only=True, allow_none=True)
    last_status = fields.String(dump_only=True, allow_none=True)


class ScheduleUpdateSchema(Schema):
    enabled = fields.Boolean()
    run_times = fields.List(fields.String(), validate=_valid_run_times)
    timezone = fields.String(validate=_valid_timezone)


class SpendStatusSchema(Schema):
    month_to_date_usd = fields.Float()
    budget_usd = fields.Float()
    remaining_usd = fields.Float()
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer()
    over_threshold = fields.Boolean()
    scheduling_enabled = fields.Boolean()
    last_run_at = UTCDateTime(allow_none=True)
    last_status = fields.String(allow_none=True)
