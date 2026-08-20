"""Marshmallow schemas for the Phase 5b notifications API: favorites, watch rules (keyword/
scope/channel-id validation), and Slack notification channels (webhook never dumped)."""

import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from marshmallow import Schema, ValidationError, fields, validate

from jae.api.schemas.fields import UTCDateTime

SCOPE_CHOICES = ["favorites", "all"]
CHANNEL_TYPE_CHOICES = ["slack"]
LOCATION_FILTER_CHOICES = ["us"]

# Advanced watch-rule condition tree (WatchRule.advanced_conditions): a small, bounded boolean
# tree of AND/OR groups over case-insensitive substring leaves. Caps keep evaluation cheap.
ADVANCED_OP_CHOICES = ["and", "or"]
ADVANCED_FIELD_CHOICES = ["title", "description", "company", "location"]
_ADVANCED_MAX_DEPTH = 3
_ADVANCED_MAX_LEAVES = 20

_HHMM = re.compile(r"^\d{2}:\d{2}$")


def _valid_hhmm(value: str) -> None:
    if not _HHMM.fullmatch(value):
        raise ValidationError(f"Invalid time {value!r}; expected HH:MM.")
    hour, minute = int(value[:2]), int(value[3:])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValidationError(f"Invalid time {value!r}; expected HH:MM.")


def _valid_timezone(value: str) -> None:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise ValidationError(f"Unknown timezone {value!r}.") from exc


def _valid_keywords(values: list[str]) -> None:
    """An empty list is valid -- it means "match all" on that side (see match.matches). A
    non-empty list, though, must contain only non-blank keywords -- a list of pure whitespace
    is neither a deliberate "match all" nor a usable keyword set."""
    if values and not all(isinstance(v, str) and v.strip() for v in values):
        raise ValidationError("Keywords must be non-empty strings.")


def _validate_advanced_node(node: Any, depth: int, leaves: list[int]) -> None:
    """Recursively validate one node of an advanced-condition tree. A node is either a GROUP
    ({"op": and|or, "children": [non-empty]}) or a LEAF ({"field": <enum>, "contains": <str>}).
    Enforces the op/field enums, a non-empty group, the depth cap, and the total-leaf cap
    (mutated through `leaves` so the count is shared across the whole recursion)."""
    if not isinstance(node, dict):
        raise ValidationError("Each condition must be an object.")
    if "op" in node:
        if node["op"] not in ADVANCED_OP_CHOICES:
            raise ValidationError(
                f"Invalid op {node['op']!r}; expected one of {ADVANCED_OP_CHOICES}."
            )
        children = node.get("children")
        if not isinstance(children, list) or not children:
            raise ValidationError("A group needs a non-empty 'children' list.")
        if depth >= _ADVANCED_MAX_DEPTH:
            raise ValidationError(f"Condition tree too deep (max {_ADVANCED_MAX_DEPTH} levels).")
        for child in children:
            _validate_advanced_node(child, depth + 1, leaves)
    elif "field" in node:
        if node["field"] not in ADVANCED_FIELD_CHOICES:
            raise ValidationError(
                f"Invalid field {node['field']!r}; expected one of {ADVANCED_FIELD_CHOICES}."
            )
        contains = node.get("contains")
        if not isinstance(contains, str) or not contains.strip():
            raise ValidationError("A condition needs a non-empty 'contains' string.")
        leaves[0] += 1
        if leaves[0] > _ADVANCED_MAX_LEAVES:
            raise ValidationError(
                f"Condition tree has too many conditions (max {_ADVANCED_MAX_LEAVES})."
            )
    else:
        raise ValidationError("Each condition must have either 'op' (a group) or 'field' (a leaf).")


def _valid_advanced_conditions(value: Any) -> None:
    """Validate the whole advanced-condition tree (None = no advanced tree, use the simple
    keyword match). The root counts as level 1, so a leaf may sit at most 3 levels deep."""
    if value is None:
        return
    _validate_advanced_node(value, depth=1, leaves=[0])


class FavoriteCompanySchema(Schema):
    id = fields.Integer(dump_only=True)
    company = fields.String(required=True, validate=validate.Length(min=1))
    job_source_id = fields.Integer(load_default=None, allow_none=True)
    created_at = UTCDateTime(dump_only=True)


class CompanySearchQuerySchema(Schema):
    q = fields.String(required=True, validate=validate.Length(min=2))


class CompanySearchResultSchema(Schema):
    """One distinct catalog company match; job_source_id is a representative source
    (an active job of theirs), for pre-filling favorite-with-source on add."""

    company = fields.String(dump_only=True)
    job_source_id = fields.Integer(dump_only=True, allow_none=True)


class WatchRuleSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(required=True, validate=validate.Length(min=1))
    title_keywords = fields.List(fields.String(), load_default=list, validate=_valid_keywords)
    description_keywords = fields.List(fields.String(), load_default=list, validate=_valid_keywords)
    scope = fields.String(required=True, validate=validate.OneOf(SCOPE_CHOICES))
    channel_ids = fields.List(fields.Integer(), required=True)
    is_active = fields.Boolean(load_default=True)
    location_filter = fields.String(
        load_default=None, allow_none=True, validate=validate.OneOf(LOCATION_FILTER_CHOICES)
    )
    advanced_conditions = fields.Raw(
        load_default=None, allow_none=True, validate=_valid_advanced_conditions
    )
    created_at = UTCDateTime(dump_only=True)


class WatchRulePatchSchema(Schema):
    name = fields.String(validate=validate.Length(min=1))
    title_keywords = fields.List(fields.String(), validate=_valid_keywords)
    description_keywords = fields.List(fields.String(), validate=_valid_keywords)
    scope = fields.String(validate=validate.OneOf(SCOPE_CHOICES))
    channel_ids = fields.List(fields.Integer())
    is_active = fields.Boolean()
    location_filter = fields.String(
        allow_none=True, validate=validate.OneOf(LOCATION_FILTER_CHOICES)
    )
    advanced_conditions = fields.Raw(allow_none=True, validate=_valid_advanced_conditions)


class WatchRulePreviewSchema(Schema):
    count = fields.Integer()


class NotificationChannelSchema(Schema):
    """Never exposes webhook_url/config_encrypted -- only the masked config_hint."""

    id = fields.Integer(dump_only=True)
    type = fields.String(dump_only=True)
    config_hint = fields.String(dump_only=True)
    is_active = fields.Boolean(dump_only=True)
    quiet_start = fields.String(dump_only=True, allow_none=True)
    quiet_end = fields.String(dump_only=True, allow_none=True)
    timezone = fields.String(dump_only=True)
    created_at = UTCDateTime(dump_only=True)


class NotificationChannelCreateSchema(Schema):
    type = fields.String(required=True, validate=validate.OneOf(CHANNEL_TYPE_CHOICES))
    webhook_url = fields.String(required=True, validate=validate.Length(min=1))
    quiet_start = fields.String(load_default=None, allow_none=True, validate=_valid_hhmm)
    quiet_end = fields.String(load_default=None, allow_none=True, validate=_valid_hhmm)
    timezone = fields.String(load_default="UTC", validate=_valid_timezone)


class NotificationChannelUpdateSchema(Schema):
    webhook_url = fields.String(validate=validate.Length(min=1))
    is_active = fields.Boolean()
    quiet_start = fields.String(allow_none=True, validate=_valid_hhmm)
    quiet_end = fields.String(allow_none=True, validate=_valid_hhmm)
    timezone = fields.String(validate=_valid_timezone)


class TestPingResultSchema(Schema):
    ok = fields.Boolean()
    error = fields.String(allow_none=True)


NOTIFY_INTERVAL_CHOICES = [15, 30, 45, 60, 75, 90, 105, 120]


class NotificationSettingsSchema(Schema):
    notify_interval_minutes = fields.Integer(dump_only=True)
    notify_urgent_emails = fields.Boolean(dump_only=True)
    heartbeat_enabled = fields.Boolean(dump_only=True)
    heartbeat_hour = fields.Integer(dump_only=True)


class NotificationSettingsUpdateSchema(Schema):
    notify_interval_minutes = fields.Integer(validate=validate.OneOf(NOTIFY_INTERVAL_CHOICES))
    notify_urgent_emails = fields.Boolean()
    heartbeat_enabled = fields.Boolean()
    heartbeat_hour = fields.Integer(validate=validate.Range(min=0, max=23))
