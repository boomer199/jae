"""Per-user PipelineAutomationSettings — lazy get-or-create for the ghosting toggle/threshold
that gates the staleness sweep and the inbound-email revival."""

from jae.core.models import PipelineAutomationSettings
from jae.extensions import db


def get_or_create_pipeline_automation_settings(user_id: int) -> PipelineAutomationSettings:
    """Return the user's PipelineAutomationSettings row, lazily creating the disabled
    21-day default if missing. Idempotent."""
    row = db.session.query(PipelineAutomationSettings).filter_by(user_id=user_id).one_or_none()
    if row is None:
        row = PipelineAutomationSettings(user_id=user_id)
        db.session.add(row)
        db.session.commit()
    return row
