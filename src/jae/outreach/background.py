"""Outreach background run: on the calling app-context, resolves the user's key + model, loads the
Contact (and any target Application/Job), profile, and outreach writing samples, runs one voice-
grounded draft, persists it to Contact.draft_subject/draft_body + a SpendLog(source="outreach"),
and exposes the threaded-run + progress registry the contacts API polls — mirrors
materials/background.py."""

import threading
import uuid
from typing import Any

from flask import Flask

from jae.core import crypto
from jae.core.models import (
    Application,
    CandidateProfile,
    Contact,
    Job,
    SpendLog,
    UserSettings,
    WritingSample,
)
from jae.drafting.estimate import resolve_model
from jae.extensions import db
from jae.outreach import ai
from jae.scoring import ai as scoring_ai
from jae.scoring.defaults import MODEL_PRICES

_RUNS: dict[str, dict[str, Any]] = {}
_RUNNING_USERS: set[int] = set()
_RUNNING_USERS_LOCK = threading.Lock()


class NoApiKeyError(Exception):
    """Raised when the user has no encrypted Anthropic API key stored -- no call ever fires."""


class AlreadyRunningError(Exception):
    """Raised when an outreach run is already in progress for this user."""


class UnknownModelError(Exception):
    """Raised BEFORE any paid call when the resolved model has no configured price."""


def _outreach_samples(user_id: int) -> list[WritingSample]:
    """Voice-ground on the user's outreach samples; fall back to all samples if they have none."""
    samples = db.session.query(WritingSample).filter_by(user_id=user_id, kind="outreach").all()
    if samples:
        return samples
    return db.session.query(WritingSample).filter_by(user_id=user_id).all()


def run_outreach(
    user_id: int,
    contact_id: int,
    intent: str,
    *,
    application_id: int | None = None,
    progress: dict[str, Any] | None = None,
) -> int:
    """Resolve key + model, load the contact/optional target job/profile/samples, run one draft,
    persist it to the Contact + a SpendLog. Returns the contact id."""
    settings = db.session.query(UserSettings).filter_by(user_id=user_id).one_or_none()
    if settings is None or not settings.anthropic_api_key_encrypted:
        raise NoApiKeyError(f"No Anthropic API key configured for user {user_id}.")

    contact = db.session.get(Contact, contact_id)
    if contact is None or contact.user_id != user_id:
        raise ValueError(f"Contact {contact_id} not found for user {user_id}.")

    model = resolve_model(user_id)
    if model not in MODEL_PRICES:
        raise UnknownModelError(
            f"No price configured for model {model!r}; refusing to run before any paid call."
        )

    application: Application | None = None
    job: Job | None = None
    if application_id is not None:
        application = db.session.get(Application, application_id)
        if application is None or application.user_id != user_id:
            raise ValueError(f"Application {application_id} not found for user {user_id}.")
        job = db.session.get(Job, application.job_id)

    if progress is not None:
        progress.update({"stage": "generating"})

    candidate = db.session.query(CandidateProfile).filter_by(user_id=user_id).one_or_none()
    profile: dict[str, Any] = candidate.structured_profile if candidate is not None else {}
    samples = _outreach_samples(user_id)

    system_prompt = ai.build_system_prompt(profile, samples, intent)
    user_content = ai.build_user_content(contact, application, job)

    client = scoring_ai.make_client(
        crypto.decrypt(settings.anthropic_api_key_encrypted), settings.ai_provider
    )
    draft, (input_tokens, output_tokens) = ai.draft_one(client, user_content, system_prompt, model)

    contact.draft_subject = draft.subject
    contact.draft_body = draft.body

    in_price, out_price = MODEL_PRICES[model]
    cost = (input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price
    db.session.add(
        SpendLog(
            user_id=user_id,
            source="outreach",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            job_count=1,
        )
    )
    db.session.commit()

    if progress is not None:
        progress.update({"stage": "done", "contact_id": contact.id})
    return contact.id


def _execute(
    app: Flask,
    user_id: int,
    token: str,
    contact_id: int,
    intent: str,
    application_id: int | None,
) -> None:
    state = _RUNS[token]
    with app.app_context():
        try:
            run_outreach(user_id, contact_id, intent, application_id=application_id, progress=state)
            state["contact_id"] = contact_id
            state["status"] = "done"
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)[:2000]
        finally:
            _RUNNING_USERS.discard(user_id)


def start_run(
    app: Flask,
    user_id: int,
    contact_id: int,
    intent: str,
    *,
    application_id: int | None = None,
) -> str:
    """Spawn a daemon thread drafting one outreach message; return a progress token. Raises
    AlreadyRunningError if an outreach run is already in progress for this user."""
    with _RUNNING_USERS_LOCK:
        if user_id in _RUNNING_USERS:
            raise AlreadyRunningError(f"An outreach run is already in progress for user {user_id}.")
        _RUNNING_USERS.add(user_id)
    token = uuid.uuid4().hex
    _RUNS[token] = {
        "status": "running",
        "stage": "starting",
        "contact_id": contact_id,
        "user_id": user_id,
    }
    thread = threading.Thread(
        target=_execute,
        args=(app, user_id, token, contact_id, intent, application_id),
        daemon=True,
    )
    thread.start()
    return token


def progress(token: str, *, user_id: int | None = None) -> dict[str, Any] | None:
    """The live progress dict for *token*, or None if unknown OR (when user_id is given) it
    belongs to a different user."""
    state = _RUNS.get(token)
    if state is None:
        return None
    if user_id is not None and state.get("user_id") != user_id:
        return None
    return state
