"""Materials background run: resolves the user's key, fetches the Application's Job/profile/
templates/writing-samples on the calling app-context, then hands PLAIN DATA to the thread-safe
résumé/letter pipelines (résumé tailoring, or voice-grounded cover-letter/Q&A generation),
persists a PreparedMaterial + SpendLog, and exposes the threaded-run + progress-registry pattern
the materials API polls -- mirrors drafting/background.py exactly.
"""

import threading
import uuid
from typing import Any

from flask import Flask

from jae.core import crypto
from jae.core.models import (
    Application,
    CandidateProfile,
    Job,
    PreparedMaterial,
    ResumeDocument,
    SpendLog,
    User,
    UserSettings,
    WritingSample,
)
from jae.extensions import db
from jae.materials import docx_edit, estimate, letter, resume
from jae.scoring import ai as scoring_ai
from jae.scoring.defaults import MODEL_PRICES

_RUNS: dict[str, dict[str, Any]] = {}
_RUNNING_USERS: set[int] = set()
# Guards the check-then-add on _RUNNING_USERS in start_run -- see drafting/background.py's
# identical lock for the Phase-3 scoring hardening lesson (racing POST /materials/run requests
# for the same user must never both start a run).
_RUNNING_USERS_LOCK = threading.Lock()

_PROMPT_VERSION = "v1"


class NoApiKeyError(Exception):
    """Raised when the user has no encrypted Anthropic API key stored -- no call ever fires."""


class AlreadyRunningError(Exception):
    """Raised when a materials run is already in progress for this user."""


class UnknownModelError(Exception):
    """Raised when the resolved materials model has no configured price. Raised BEFORE any
    paid call so a mispriced/unrecognized model can never be run against."""


class NoBaseResumeError(Exception):
    """Raised for kind="tailored_resume" when the user has no uploaded ResumeDocument."""


def _resume_text_from_docx(resume_doc: ResumeDocument | None) -> str | None:
    """Flatten the uploaded base-résumé DOCX to plain text for grounding, or None if there's no
    document (or it can't be parsed). Replaces the retired paste-résumé field: the résumé text used
    by materials now comes straight from the file uploaded under Application materials."""
    if resume_doc is None or not resume_doc.docx:
        return None
    try:
        paras = docx_edit.parse_paragraphs(resume_doc.docx)
    except Exception:
        return None
    lines = [p["text"] for p in paras if p["text"].strip()]
    text = "\n".join(lines).strip()
    return text or None


def _profile_dict(
    candidate: CandidateProfile | None,
    user_email: str | None = None,
    resume_text: str | None = None,
) -> dict[str, Any]:
    """The candidate's structured_profile, plus résumé text under the "resume_text" key for
    factual grounding. `resume_text` (extracted from the uploaded base-résumé DOCX) is preferred;
    it falls back to the legacy CandidateProfile.resume_text column when no document is uploaded.
    `user_email` (the account email) is seeded into profile["contact"]["email"] so the generated
    cover letter's header carries it even when the structured profile omits it."""
    profile: dict[str, Any] = dict(candidate.structured_profile) if candidate is not None else {}
    text = resume_text or (candidate.resume_text if candidate is not None else None)
    if text:
        profile["resume_text"] = text
    if user_email:
        contact = dict(profile.get("contact") or {})
        contact.setdefault("email", user_email)
        profile["contact"] = contact
    return profile


def run_materials(
    user_id: int,
    application_id: int,
    kind: str,
    *,
    question: str | None = None,
    progress: dict[str, Any] | None = None,
) -> int:
    """Resolve key + model, load the Application's Job/profile/templates/writing-samples, run
    the résumé-tailoring or voice-grounded letter/Q&A pipeline, and persist a PreparedMaterial
    + a SpendLog row covering the pipeline's actual reported usage. Returns the new
    PreparedMaterial's id."""
    settings = db.session.query(UserSettings).filter_by(user_id=user_id).one_or_none()
    if settings is None or not settings.anthropic_api_key_encrypted:
        raise NoApiKeyError(f"No Anthropic API key configured for user {user_id}.")

    application = db.session.get(Application, application_id)
    if application is None or application.user_id != user_id:
        raise ValueError(f"Application {application_id} not found for user {user_id}.")

    model = estimate.resolve_model(user_id)
    if model not in MODEL_PRICES:
        raise UnknownModelError(
            f"No price configured for model {model!r}; refusing to run before any paid call."
        )

    base_resume_docx: bytes | None = None
    if kind == "tailored_resume":
        resume_row = db.session.query(ResumeDocument).filter_by(user_id=user_id).one_or_none()
        if resume_row is None:
            raise NoBaseResumeError(f"No base résumé uploaded for user {user_id}.")
        base_resume_docx = resume_row.docx

    if progress is not None:
        progress.update({"stage": "generating"})

    job_row = db.session.get(Job, application.job_id)
    assert job_row is not None
    job = resume.JobInfo(
        company=job_row.company,
        title=job_row.title,
        description=job_row.description,
        location=job_row.location or "",
    )

    candidate = db.session.query(CandidateProfile).filter_by(user_id=user_id).one_or_none()
    account = db.session.get(User, user_id)
    resume_doc = db.session.query(ResumeDocument).filter_by(user_id=user_id).one_or_none()
    profile = _profile_dict(
        candidate, account.email if account else None, _resume_text_from_docx(resume_doc)
    )
    sample_rows = db.session.query(WritingSample).filter_by(user_id=user_id).all()
    samples = [{"kind": s.kind, "title": s.title, "body": s.body} for s in sample_rows]

    client = scoring_ai.make_client(
        crypto.decrypt(settings.anthropic_api_key_encrypted), settings.ai_provider
    )

    content: dict[str, Any]
    docx_bytes: bytes | None
    status: str
    usage: tuple[int, int]

    if kind == "tailored_resume":
        assert base_resume_docx is not None
        result = resume.tailor_resume(client, base_resume_docx, job, profile, model=model)
        docx_bytes, status = result.docx, "ok"
        content = {"bullet_map": result.bullet_map}
        usage = result.usage
    elif kind == "cover_letter":
        grounded = letter.generate_grounded(
            client, kind="cover_letter", job=job, profile=profile, samples=samples, model=model
        )
        docx_bytes = letter.render_cover_letter(grounded.paragraphs, profile, job)
        status = "ok"
        content = {
            "text": "\n\n".join(grounded.paragraphs),
            "kept": len(grounded.sentences),
            "dropped": grounded.dropped,
        }
        usage = grounded.usage
    elif kind == "qa":
        grounded = letter.generate_grounded(
            client,
            kind="qa",
            job=job,
            profile=profile,
            samples=samples,
            question=question,
            model=model,
        )
        docx_bytes = None
        status = "ok"
        content = {
            "text": "\n\n".join(grounded.paragraphs),
            "kept": len(grounded.sentences),
            "dropped": grounded.dropped,
        }
        usage = grounded.usage
    else:
        raise ValueError(f"Unknown material kind: {kind!r}")

    # Re-generate replaces the stored material (version history is out of scope) -- drop any
    # prior PreparedMaterial for this exact (user, application, kind) before inserting the new
    # one, so a second run of the same kind never leaves more than one row behind.
    db.session.query(PreparedMaterial).filter_by(
        user_id=user_id, application_id=application_id, kind=kind
    ).delete(synchronize_session=False)

    material = PreparedMaterial(
        user_id=user_id,
        application_id=application_id,
        kind=kind,
        question=question if kind == "qa" else None,
        content=content,
        docx=docx_bytes,
        model=model,
        prompt_version=_PROMPT_VERSION,
        status=status,
    )
    db.session.add(material)

    input_tokens, output_tokens = usage
    in_price, out_price = MODEL_PRICES[model]
    cost = (input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price
    db.session.add(
        SpendLog(
            user_id=user_id,
            source="materials",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            job_count=1,
        )
    )
    db.session.commit()

    if progress is not None:
        progress.update({"stage": "done", "material_id": material.id})

    return material.id


def _execute(
    app: Flask,
    user_id: int,
    token: str,
    application_id: int,
    kind: str,
    question: str | None,
) -> None:
    state = _RUNS[token]
    with app.app_context():
        try:
            material_id = run_materials(
                user_id, application_id, kind, question=question, progress=state
            )
            state["material_id"] = material_id
            state["status"] = "done"
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)[:2000]
        finally:
            _RUNNING_USERS.discard(user_id)


def start_run(
    app: Flask, user_id: int, application_id: int, kind: str, *, question: str | None = None
) -> str:
    """Spawn a daemon thread generating one material for `application_id`; return a progress
    token. Raises AlreadyRunningError if a materials run is already in progress for this user."""
    with _RUNNING_USERS_LOCK:
        if user_id in _RUNNING_USERS:
            raise AlreadyRunningError(f"A materials run is already in progress for user {user_id}.")
        _RUNNING_USERS.add(user_id)
    token = uuid.uuid4().hex
    _RUNS[token] = {
        "status": "running",
        "stage": "starting",
        "material_id": None,
        "user_id": user_id,
    }
    thread = threading.Thread(
        target=_execute,
        args=(app, user_id, token, application_id, kind, question),
        daemon=True,
    )
    thread.start()
    return token


def progress(token: str, *, user_id: int | None = None) -> dict[str, Any] | None:
    """Return the live progress dict for *token*, or None if the token is unknown OR
    (when `user_id` is given) belongs to a different user."""
    state = _RUNS.get(token)
    if state is None:
        return None
    if user_id is not None and state.get("user_id") != user_id:
        return None
    return state
