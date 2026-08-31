"""Contacts API blueprint — the networking CRM: ownership-checked contact CRUD (with a nested
interactions detail like getApplication), the interaction timeline/reminder endpoints, and the
cost-gated outreach draft estimate/run/progress endpoints. All rows are user-scoped."""

from typing import Any, Protocol

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.contacts import (
    ContactCreateSchema,
    ContactDetailSchema,
    ContactInteractionCreateSchema,
    ContactInteractionSchema,
    ContactInteractionUpdateSchema,
    ContactListItemSchema,
    ContactListItemWithDraftSchema,
    ContactQuerySchema,
    ContactUpdateSchema,
    OutreachEstimateSchema,
    OutreachRunProgressSchema,
    OutreachRunRequestSchema,
    OutreachRunTokenSchema,
)
from jae.core.models import Application, Contact, ContactInteraction, FavoriteCompany, UserSettings
from jae.core.security import current_user_id
from jae.extensions import db
from jae.outreach import background as outreach_background
from jae.outreach import estimate as outreach_estimate

blp = Blueprint("Contacts", __name__, url_prefix="/api/contacts", description="Networking contacts")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _validate_optional_anchors(data: dict[str, Any]) -> None:
    """A contact's optional application_id/favorite_company_id must reference the caller's own
    rows (mirrors favorites._validate_job_source): 422 on a missing or foreign reference."""
    uid = current_user_id()
    application_id = data.get("application_id")
    if application_id is not None:
        application = db.session.get(Application, application_id)
        if application is None or application.user_id != uid:
            abort(422, message="Unknown application_id.")
    favorite_company_id = data.get("favorite_company_id")
    if favorite_company_id is not None:
        favorite = db.session.get(FavoriteCompany, favorite_company_id)
        if favorite is None or favorite.user_id != uid:
            abort(422, message="Unknown favorite_company_id.")


def _detail(contact: Contact) -> dict[str, Any]:
    """Contact plus its interaction timeline (newest first). Mirrors applications._detail."""
    interactions = (
        db.session.query(ContactInteraction)
        .filter_by(contact_id=contact.id)
        .order_by(ContactInteraction.created_at.desc(), ContactInteraction.id.desc())
        .all()
    )
    return {
        "id": contact.id,
        "name": contact.name,
        "company": contact.company,
        "title": contact.title,
        "relationship": contact.relationship,
        "status": contact.status,
        "application_id": contact.application_id,
        "favorite_company_id": contact.favorite_company_id,
        "email": contact.email,
        "linkedin_url": contact.linkedin_url,
        "notes": contact.notes,
        "draft_subject": contact.draft_subject,
        "draft_body": contact.draft_body,
        "created_at": contact.created_at,
        "updated_at": contact.updated_at,
        "interactions": interactions,
    }


@blp.route("")
class Contacts(MethodView):
    @blp.doc(operationId="listContacts")
    @blp.arguments(ContactQuerySchema, location="query")
    @blp.response(200, ContactListItemSchema(many=True))
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> list[Contact]:
        query = db.session.query(Contact).filter_by(user_id=current_user_id())
        if query_args.get("status"):
            query = query.filter(Contact.status == query_args["status"])
        if query_args.get("company"):
            query = query.filter(Contact.company == query_args["company"])
        return query.order_by(Contact.name).all()

    @blp.doc(operationId="createContact")
    @blp.arguments(ContactCreateSchema)
    @blp.response(201, ContactListItemWithDraftSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> Contact:
        _validate_optional_anchors(data)
        contact = Contact(user_id=current_user_id(), **data)
        db.session.add(contact)
        db.session.commit()
        return contact


@blp.route("/<int:contact_id>")
class ContactItem(MethodView):
    @blp.doc(operationId="getContact")
    @blp.response(200, ContactDetailSchema)
    @jwt_required()
    def get(self, contact_id: int) -> dict[str, Any]:
        return _detail(_owned_or_404(Contact, contact_id))

    @blp.doc(operationId="updateContact")
    @blp.arguments(ContactUpdateSchema)
    @blp.response(200, ContactListItemWithDraftSchema)
    @jwt_required()
    def patch(self, data: dict[str, Any], contact_id: int) -> Contact:
        contact = _owned_or_404(Contact, contact_id)
        _validate_optional_anchors(data)
        for key, value in data.items():
            setattr(contact, key, value)
        db.session.commit()
        return contact

    @blp.doc(operationId="deleteContact")
    @blp.response(204)
    @jwt_required()
    def delete(self, contact_id: int) -> None:
        contact = _owned_or_404(Contact, contact_id)
        db.session.query(ContactInteraction).filter_by(contact_id=contact.id).delete(
            synchronize_session=False
        )
        db.session.delete(contact)
        db.session.commit()


def _owned_interaction_or_404(contact_id: int, interaction_id: int) -> ContactInteraction:
    """The interaction must be the caller's AND belong to the given contact (which is also the
    caller's — verified by the route first fetching the contact via _owned_or_404)."""
    row = _owned_or_404(ContactInteraction, interaction_id)
    if row.contact_id != contact_id:
        abort(404, message="Not found.")
    return row


@blp.route("/<int:contact_id>/interactions")
class ContactInteractions(MethodView):
    @blp.doc(operationId="addContactInteraction")
    @blp.arguments(ContactInteractionCreateSchema)
    @blp.response(201, ContactInteractionSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], contact_id: int) -> ContactInteraction:
        _owned_or_404(Contact, contact_id)
        is_reminder = data["kind"] == "reminder"
        interaction = ContactInteraction(
            user_id=current_user_id(),
            contact_id=contact_id,
            kind=data["kind"],
            body=data["body"],
            # A reminder is a future nudge (pending, with a due date); anything else is a logged
            # touchpoint (done, no due date) even if a due_at was accidentally supplied.
            due_at=data["due_at"] if is_reminder else None,
            status="pending" if is_reminder else "done",
        )
        db.session.add(interaction)
        db.session.commit()
        return interaction


@blp.route("/<int:contact_id>/interactions/<int:interaction_id>")
class ContactInteractionItem(MethodView):
    @blp.doc(operationId="updateContactInteraction")
    @blp.arguments(ContactInteractionUpdateSchema)
    @blp.response(200, ContactInteractionSchema)
    @jwt_required()
    def patch(
        self, data: dict[str, Any], contact_id: int, interaction_id: int
    ) -> ContactInteraction:
        _owned_or_404(Contact, contact_id)
        interaction = _owned_interaction_or_404(contact_id, interaction_id)
        for key, value in data.items():
            setattr(interaction, key, value)
        # A reminder must always keep a due date; clearing it would leave a "pending" reminder
        # the due-date query (due_at <= now) can never surface — a silently lost nudge.
        if interaction.kind == "reminder" and interaction.due_at is None:
            db.session.rollback()
            abort(422, message="A reminder requires a due_at.")
        db.session.commit()
        return interaction

    @blp.doc(operationId="deleteContactInteraction")
    @blp.response(204)
    @jwt_required()
    def delete(self, contact_id: int, interaction_id: int) -> None:
        _owned_or_404(Contact, contact_id)
        interaction = _owned_interaction_or_404(contact_id, interaction_id)
        db.session.delete(interaction)
        db.session.commit()


@blp.route("/<int:contact_id>/outreach/estimate")
class ContactOutreachEstimate(MethodView):
    @blp.doc(operationId="getOutreachEstimate")
    @blp.response(200, OutreachEstimateSchema)
    @jwt_required()
    def get(self, contact_id: int) -> dict[str, Any]:
        _owned_or_404(Contact, contact_id)
        return outreach_estimate.estimate_outreach(current_user_id())


@blp.route("/<int:contact_id>/outreach/run")
class ContactOutreachRun(MethodView):
    @blp.doc(operationId="runOutreach")
    @blp.arguments(OutreachRunRequestSchema)
    @blp.response(202, OutreachRunTokenSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], contact_id: int) -> dict[str, str]:
        uid = current_user_id()
        _owned_or_404(Contact, contact_id)

        settings = db.session.query(UserSettings).filter_by(user_id=uid).one_or_none()
        if settings is None or not settings.anthropic_api_key_encrypted:
            abort(422, message="Add your Anthropic key in Settings.")

        application_id = data.get("application_id")
        if application_id is not None:
            _owned_or_404(Application, application_id)

        try:
            token = outreach_background.start_run(
                current_app._get_current_object(),  # type: ignore[attr-defined]
                uid,
                contact_id,
                data["intent"],
                application_id=application_id,
            )
        except outreach_background.AlreadyRunningError as exc:
            abort(409, message=str(exc))
        return {"token": token}


@blp.route("/outreach/run/<string:token>")
class ContactOutreachProgress(MethodView):
    @blp.doc(operationId="getOutreachRunProgress")
    @blp.response(200, OutreachRunProgressSchema)
    @jwt_required()
    def get(self, token: str) -> dict[str, Any]:
        state = outreach_background.progress(token, user_id=current_user_id())
        if state is None:
            abort(404, message="Unknown run token.")
        assert state is not None
        return state
