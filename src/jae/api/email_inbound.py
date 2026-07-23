"""Email inbound ingestion API — the single provider-agnostic entry point a mail transport
(IMAP/SES/Mailgun/SendGrid) calls; token-authed (constant-time), never JWT, since no mail
provider can send a bearer token."""

import hmac
from datetime import UTC, datetime
from typing import Any

from flask.views import MethodView
from flask_smorest import Blueprint, abort

from jae.api.schemas.email import EmailInboundResultSchema, EmailInboundSchema
from jae.core.models import EmailIntakeSettings, EmailMessage
from jae.email_intake import parse, pipeline
from jae.extensions import db

blp = Blueprint(
    "EmailInbound", __name__, url_prefix="/api/email", description="Inbound email ingestion"
)


def _resolve_user_id(token: str) -> int | None:
    """Constant-time token resolution: compare against every row via hmac.compare_digest rather
    than filtering by token in SQL, so an unknown/absent token is indistinguishable (in both
    response and timing) from a near-miss guess. inbound_token is unique, so at most one row
    ever matches; the loop still runs to completion rather than breaking early."""
    matched_user_id: int | None = None
    for row in db.session.query(EmailIntakeSettings).all():
        if hmac.compare_digest(row.inbound_token, token):
            matched_user_id = row.user_id
    return matched_user_id


@blp.route("/inbound")
class EmailInbound(MethodView):
    @blp.doc(operationId="ingestInboundEmail")
    @blp.arguments(EmailInboundSchema)
    @blp.response(200, EmailInboundResultSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        user_id = _resolve_user_id(data["token"])
        if user_id is None:
            abort(404, message="Not found.")
        assert user_id is not None

        from_addr, from_domain = parse.parse_address(data["from_"])
        email = EmailMessage(
            user_id=user_id,
            from_addr=from_addr,
            from_domain=from_domain,
            subject=data["subject"],
            body_text=data["body"],
            received_at=data["received_at"] or datetime.now(UTC),
        )
        db.session.add(email)
        db.session.commit()

        pipeline.process(email.id)

        refreshed = db.session.get(EmailMessage, email.id)
        assert refreshed is not None
        return {"id": refreshed.id, "status": refreshed.status}
