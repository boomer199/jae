"""Tests for the drafting AI core: the prompt-injection boundary (system vs. user turn) and the
structured Anthropic call, with the SDK client seam patched — no network calls.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from flask import Flask

from jae.core.models import Application, FollowUp, Job, Note, Stage, WritingSample
from jae.drafting import ai
from jae.extensions import db


def test_build_system_prompt_excludes_job_data_and_has_sample_and_anti_fabrication() -> None:
    profile = {"identity": {"name": "Everett"}}
    samples = [
        WritingSample(
            user_id=1, kind="cover_letter", title="Cover letter", body="Distinctive voice text."
        )
    ]
    prompt = ai.build_system_prompt(profile, samples, "nudge")

    assert "Distinctive voice text." in prompt  # writing-sample body (few-shot)
    assert "ANTI-FABRICATION" in prompt
    assert "Everett" in prompt  # candidate fact


def test_build_system_prompt_falls_back_to_custom_intent_for_unknown_kind() -> None:
    prompt = ai.build_system_prompt({}, [], "not-a-real-kind")
    assert ai._KIND_INTENTS["custom"] in prompt


def _seed_application(user_id: int, dedup_hash: str) -> tuple[Application, Job]:
    stage = Stage(user_id=user_id, key="applied", display_name="Applied", order=0, group_="open")
    db.session.add(stage)
    db.session.flush()
    job = Job(
        user_id=user_id,
        dedup_hash=dedup_hash,
        company="Acme Corp",
        title="Backend Engineer",
        description="Build APIs. " + "x" * 3000,
        source_key="greenhouse",
    )
    db.session.add(job)
    db.session.flush()
    application = Application(user_id=user_id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return application, job


def test_build_user_content_contains_job_excerpt_and_notes_but_is_truncated(app: Flask) -> None:
    with app.app_context():
        from jae.core.models import User

        user = User(email="x@example.com", password_hash="x", display_name="X")
        db.session.add(user)
        db.session.flush()
        application, job = _seed_application(user.id, "h1")
        followup = FollowUp(
            user_id=user.id,
            application_id=application.id,
            kind="nudge",
            title="Nudge Acme",
            due_at=datetime.now(UTC) - timedelta(days=1),
            status="pending",
        )
        db.session.add(followup)
        db.session.add(Note(application_id=application.id, body="Recruiter said 2 weeks."))
        db.session.commit()

        content = ai.build_user_content(followup, application, job)

        assert job.company in content
        assert job.title in content
        assert "JOB EXCERPT" in content
        assert "Recruiter said 2 weeks." in content
        assert len(content) < len(job.description)  # the excerpt is truncated, not the full job


def test_build_system_prompt_never_contains_the_job_description(app: Flask) -> None:
    with app.app_context():
        from jae.core.models import User

        user = User(email="y@example.com", password_hash="x", display_name="Y")
        db.session.add(user)
        db.session.flush()
        application, job = _seed_application(user.id, "h2")
        db.session.commit()

        prompt = ai.build_system_prompt({}, [], "nudge")
        assert job.description not in prompt
        assert job.company not in prompt


def test_draft_one_parses_structured_payload_and_returns_usage() -> None:
    canned = ai.Draft(subject="Following up on Backend Engineer", body="Hi team, ...")
    final_message: Any = MagicMock()
    final_message.parsed_output = canned
    final_message.usage.input_tokens = 300
    final_message.usage.output_tokens = 80

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value.get_final_message.return_value = final_message
    stream_cm.__exit__.return_value = False
    fake_client: Any = MagicMock()
    fake_client.messages.stream.return_value = stream_cm

    draft, usage = ai.draft_one(fake_client, "user content", "system prompt", "claude-haiku-4-5")

    assert draft is canned
    assert usage == (300, 80)

    fake_client.messages.stream.assert_called_once()
    _, kwargs = fake_client.messages.stream.call_args
    assert kwargs["model"] == "claude-haiku-4-5"
    assert kwargs["system"] == "system prompt"
    assert kwargs["output_format"] is ai.Draft
    assert kwargs["messages"] == [{"role": "user", "content": "user content"}]


def test_draft_one_omits_thinking_for_haiku_which_rejects_adaptive_thinking() -> None:
    canned = ai.Draft(subject="s", body="b")
    final_message: Any = MagicMock()
    final_message.parsed_output = canned
    final_message.usage.input_tokens = 10
    final_message.usage.output_tokens = 5

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value.get_final_message.return_value = final_message
    stream_cm.__exit__.return_value = False
    fake_client: Any = MagicMock()
    fake_client.messages.stream.return_value = stream_cm

    ai.draft_one(fake_client, "content", "sys", "claude-haiku-4-5")

    _, kwargs = fake_client.messages.stream.call_args
    assert "thinking" not in kwargs


def test_draft_one_includes_adaptive_thinking_for_claude_sonnet_5() -> None:
    canned = ai.Draft(subject="s", body="b")
    final_message: Any = MagicMock()
    final_message.parsed_output = canned
    final_message.usage.input_tokens = 10
    final_message.usage.output_tokens = 5

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value.get_final_message.return_value = final_message
    stream_cm.__exit__.return_value = False
    fake_client: Any = MagicMock()
    fake_client.messages.stream.return_value = stream_cm

    ai.draft_one(fake_client, "content", "sys", "claude-sonnet-5")

    _, kwargs = fake_client.messages.stream.call_args
    assert kwargs["thinking"] == {"type": "adaptive"}


def test_draft_one_raises_no_parsable_output_error_when_parsed_output_is_none() -> None:
    final_message: Any = MagicMock()
    final_message.parsed_output = None

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value.get_final_message.return_value = final_message
    stream_cm.__exit__.return_value = False
    fake_client: Any = MagicMock()
    fake_client.messages.stream.return_value = stream_cm

    with pytest.raises(ValueError, match="no parsable structured output"):
        ai.draft_one(fake_client, "content", "sys", "claude-haiku-4-5")
