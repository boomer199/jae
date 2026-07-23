"""Tests for the Phase 5d IMAP mailbox reader: a FakeIMAP double patched over
`mailbox._connect` -- no live IMAP connection is ever made. Covers forward-only first sync,
UIDVALIDITY reseed, watermarked fetch/parse, HTML fallback, and the never-raise contract."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

from flask import Flask

from jae.core import crypto
from jae.core.models import EmailIntakeSettings, User
from jae.email_intake import mailbox
from jae.extensions import db

_DATE = "Wed, 15 Jul 2026 12:00:00 +0000"


class FakeIMAP:
    """Stands in for imaplib.IMAP4 -- implements just the surface mailbox.py calls
    (select/response/uid/logout) against an in-memory {uid: raw_bytes} mailbox."""

    def __init__(self, messages: dict[int, bytes], uidvalidity: int = 100) -> None:
        self.messages = messages
        self.uidvalidity = uidvalidity
        self.logged_out = False
        self.selected_readonly: bool | None = None

    def select(self, mailbox_name: str, readonly: bool = False) -> tuple[str, list[Any]]:
        self.selected_readonly = readonly
        return "OK", [str(len(self.messages)).encode()]

    def response(self, code: str) -> tuple[str, list[Any]]:
        if code == "UIDVALIDITY":
            return "OK", [str(self.uidvalidity).encode()]
        return "NO", [None]

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        command = command.upper()
        if command == "SEARCH":
            criteria = args[0] if args else "ALL"
            uids = sorted(self.messages)
            if criteria != "ALL":
                start = int(criteria.split()[1].split(":")[0])
                uids = [u for u in uids if u >= start]
            return "OK", [" ".join(str(u) for u in uids).encode()]
        if command == "FETCH":
            uid = int(args[0])
            raw = self.messages.get(uid)
            if raw is None:
                return "NO", []
            return "OK", [(f"{uid} (UID {uid} RFC822 {{{len(raw)}}}".encode(), raw), b")"]
        raise AssertionError(f"unexpected uid command: {command}")

    def logout(self) -> tuple[str, list[Any]]:
        self.logged_out = True
        return "BYE", [b"logged out"]


def _raw_plain(from_addr: str, subject: str, body: str, date: str = _DATE) -> bytes:
    return (
        f"From: {from_addr}\r\n"
        f"Subject: {subject}\r\n"
        f"Date: {date}\r\n"
        f"Content-Type: text/plain; charset=utf-8\r\n"
        f"\r\n"
        f"{body}\r\n"
    ).encode()


def _raw_html(from_addr: str, subject: str, html_body: str, date: str = _DATE) -> bytes:
    return (
        f"From: {from_addr}\r\n"
        f"Subject: {subject}\r\n"
        f"Date: {date}\r\n"
        f"Content-Type: text/html; charset=utf-8\r\n"
        f"\r\n"
        f"{html_body}\r\n"
    ).encode()


def _settings(
    *,
    email: str,
    imap_last_uid: int | None = None,
    imap_uidvalidity: int | None = None,
) -> EmailIntakeSettings:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    settings = EmailIntakeSettings(
        user_id=user.id,
        inbound_token=f"tok-{email}",
        imap_username="jobs@example.com",
        imap_password_encrypted=crypto.encrypt("app-password"),
        imap_folder="INBOX",
        imap_last_uid=imap_last_uid,
        imap_uidvalidity=imap_uidvalidity,
    )
    db.session.add(settings)
    db.session.commit()
    return settings


def test_first_run_seeds_watermark_to_max_uid_and_ingests_nothing(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-a@example.com", imap_last_uid=None, imap_uidvalidity=None)
        fake = FakeIMAP(
            {
                1: _raw_plain("jobs@acme.com", "First", "hello"),
                5: _raw_plain("jobs@acme.com", "Fifth", "hello"),
            },
            uidvalidity=100,
        )

        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "ok"
        assert result.error is None
        assert result.messages == []
        assert result.last_uid == 5
        assert result.uidvalidity == 100
        assert fake.selected_readonly is True
        assert fake.logged_out is True


def test_first_run_with_empty_mailbox_seeds_watermark_to_zero(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-empty@example.com")
        fake = FakeIMAP({}, uidvalidity=42)

        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "ok"
        assert result.messages == []
        assert result.last_uid == 0
        assert result.uidvalidity == 42


def test_watermarked_fetch_parses_and_advances_last_uid(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-b@example.com", imap_last_uid=5, imap_uidvalidity=100)
        fake = FakeIMAP(
            {
                5: _raw_plain("old@acme.com", "Old", "should not be fetched"),
                6: _raw_plain(
                    "Recruiter <Jobs@Acme.COM>", "Interview invite", "Please pick a time."
                ),
                8: _raw_plain("jobs@acme.com", "Follow-up", "Any updates?"),
            },
            uidvalidity=100,
        )

        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "ok"
        assert result.error is None
        assert result.last_uid == 8
        assert result.uidvalidity == 100
        assert [m.uid for m in result.messages] == [6, 8]

        first = result.messages[0]
        assert first.from_field == "jobs@acme.com"  # parsed + lowercased via parse_address
        assert first.subject == "Interview invite"
        assert first.body_text.strip() == "Please pick a time."
        assert first.received_at.tzinfo is None
        assert first.received_at == first.received_at.replace(
            year=2026, month=7, day=15, hour=12, minute=0, second=0, microsecond=0
        )

        second = result.messages[1]
        assert second.subject == "Follow-up"
        assert second.body_text.strip() == "Any updates?"


def test_html_only_message_falls_back_to_stripped_text(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-c@example.com", imap_last_uid=0, imap_uidvalidity=100)
        fake = FakeIMAP(
            {
                1: _raw_html(
                    "jobs@acme.com",
                    "Offer",
                    "<html><body><p>Congrats! <b>You got the job.</b></p></body></html>",
                )
            },
            uidvalidity=100,
        )

        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "ok"
        assert len(result.messages) == 1
        body = result.messages[0].body_text
        assert "<" not in body
        assert ">" not in body
        assert "Congrats!" in body
        assert "You got the job." in body


def test_uidvalidity_change_reseeds_forward_only(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-d@example.com", imap_last_uid=3, imap_uidvalidity=100)
        fake = FakeIMAP(
            {
                1: _raw_plain("jobs@acme.com", "Old 1", "x"),
                2: _raw_plain("jobs@acme.com", "Old 2", "x"),
                9: _raw_plain("jobs@acme.com", "New", "x"),
            },
            uidvalidity=999,  # mailbox was rebuilt server-side -- UIDVALIDITY changed
        )

        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "ok"
        assert result.error is None
        assert result.messages == []
        assert result.last_uid == 9
        assert result.uidvalidity == 999


def test_login_failure_returns_auth_error_and_never_raises(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-e@example.com", imap_last_uid=5, imap_uidvalidity=100)

        with patch.object(
            mailbox, "_connect", side_effect=RuntimeError("LOGIN failed: invalid credentials")
        ):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "auth_error"
        assert result.messages == []
        assert result.error is not None
        assert "invalid credentials" in result.error


def test_fetch_error_after_connect_returns_error_status_and_never_raises(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-f@example.com", imap_last_uid=5, imap_uidvalidity=100)

        class ExplodingIMAP(FakeIMAP):
            def select(self, mailbox_name: str, readonly: bool = False) -> tuple[str, list[Any]]:
                raise RuntimeError("connection reset")

        with patch.object(mailbox, "_connect", return_value=ExplodingIMAP({})):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "error"
        assert result.messages == []
        assert result.error is not None
        assert "connection reset" in result.error


def test_test_connection_ok(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-g@example.com")
        fake = FakeIMAP({})

        with patch.object(mailbox, "_connect", return_value=fake):
            ok, error = mailbox.test_connection(settings)

        assert (ok, error) == (True, None)
        assert fake.logged_out is True


def test_test_connection_failure(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-h@example.com")

        with patch.object(mailbox, "_connect", side_effect=RuntimeError("bad credentials")):
            ok, error = mailbox.test_connection(settings)

        assert ok is False
        assert error is not None
        assert "bad credentials" in error


def test_bogus_subject_charset_is_decoded_best_effort_and_message_kept(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-j@example.com", imap_last_uid=0, imap_uidvalidity=100)
        raw = (
            b"From: jobs@acme.com\r\n"
            b"Subject: =?bogus-charset-xyz?B?SGVsbG8=?=\r\n"
            b"Date: " + _DATE.encode() + b"\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"body\r\n"
        )
        fake = FakeIMAP({1: raw}, uidvalidity=100)

        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "ok"
        assert result.error is None
        assert len(result.messages) == 1
        assert result.messages[0].subject == "Hello"


def test_auth_error_preserves_prior_watermark_instead_of_wiping_it(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-k@example.com", imap_last_uid=42, imap_uidvalidity=100)

        with patch.object(mailbox, "_connect", side_effect=RuntimeError("bad credentials")):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "auth_error"
        assert result.last_uid == 42
        assert result.uidvalidity == 100


def test_fetch_error_preserves_prior_watermark_instead_of_wiping_it(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-l@example.com", imap_last_uid=42, imap_uidvalidity=100)

        class ExplodingIMAP(FakeIMAP):
            def select(self, mailbox_name: str, readonly: bool = False) -> tuple[str, list[Any]]:
                raise RuntimeError("connection reset")

        with patch.object(mailbox, "_connect", return_value=ExplodingIMAP({})):
            result = mailbox.fetch_new_messages(settings)

        assert result.status == "error"
        assert result.last_uid == 42
        assert result.uidvalidity == 100


def test_connect_passes_the_configured_imap_timeout_to_imap4_ssl(app: Flask) -> None:
    """Finding #1: a black-holed host / wrong port must not hang forever -- _connect must pass
    the configured IMAP_TIMEOUT_SECONDS through to imaplib.IMAP4_SSL as an explicit timeout=,
    exactly like every other network call in this repo (scraping/http.py, ai/client.py)."""
    with app.app_context():
        app.config["IMAP_TIMEOUT_SECONDS"] = 7
        settings = _settings(email="mbx-timeout-a@example.com")

        with patch.object(mailbox.imaplib, "IMAP4_SSL") as mock_ssl:
            mock_ssl.return_value = MagicMock()
            mailbox._connect(settings)

        mock_ssl.assert_called_once_with(settings.imap_host, settings.imap_port, timeout=7)


def test_connect_uses_the_default_20s_timeout_when_unconfigured(app: Flask) -> None:
    """The Flask app config always sets IMAP_TIMEOUT_SECONDS (config.py's load_config default
    is 20), so this exercises the same default the app.config.get(...) fallback documents."""
    with app.app_context():
        assert app.config["IMAP_TIMEOUT_SECONDS"] == 20  # config.py's local-dev default
        settings = _settings(email="mbx-timeout-b@example.com")

        with patch.object(mailbox.imaplib, "IMAP4_SSL") as mock_ssl:
            mock_ssl.return_value = MagicMock()
            mailbox._connect(settings)

        mock_ssl.assert_called_once_with(settings.imap_host, settings.imap_port, timeout=20)


def test_received_at_falls_back_to_now_when_date_header_missing(app: Flask) -> None:
    with app.app_context():
        settings = _settings(email="mbx-i@example.com", imap_last_uid=0, imap_uidvalidity=100)
        raw = (
            b"From: jobs@acme.com\r\n"
            b"Subject: No date\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"body\r\n"
        )
        fake = FakeIMAP({1: raw}, uidvalidity=100)

        before = datetime.now(UTC).replace(tzinfo=None)
        with patch.object(mailbox, "_connect", return_value=fake):
            result = mailbox.fetch_new_messages(settings)
        after = datetime.now(UTC).replace(tzinfo=None)

        assert len(result.messages) == 1
        received = result.messages[0].received_at
        assert received.tzinfo is None
        assert before <= received <= after
