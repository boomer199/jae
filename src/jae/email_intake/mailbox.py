"""Read-only IMAP mailbox reader (Phase 5d): fetches new mail since a UID watermark,
forward-only first sync / UIDVALIDITY reseed, and parses From/Subject/body. `_connect` is the
sole network seam -- every other function is exception-safe and never raises."""

import imaplib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import message_from_bytes
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any

import structlog
from flask import current_app

from jae.core import crypto
from jae.core.models import EmailIntakeSettings
from jae.email_intake.parse import parse_address

_log = structlog.get_logger("jae.email_intake.mailbox")

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"(?is)<(script|style)\b[^>]*>.*?</\1>")
_WHITESPACE_RE = re.compile(r"[ \t]+")

# Fallback only -- mailbox always runs inside an app context (the poll tick and the
# /test|/sync HTTP handlers all push one, same as crypto.decrypt's current_app.config read
# just below), so config.IMAP_TIMEOUT_SECONDS is normally what's actually used.
_DEFAULT_IMAP_TIMEOUT_SECONDS = 20


@dataclass(frozen=True)
class ParsedInbound:
    uid: int
    from_field: str
    subject: str
    body_text: str
    received_at: datetime


@dataclass(frozen=True)
class MailboxFetch:
    messages: list[ParsedInbound]
    last_uid: int | None
    uidvalidity: int | None
    status: str
    error: str | None


def _connect(settings: EmailIntakeSettings) -> imaplib.IMAP4:
    """The sole network seam -- IMAP4_SSL then login. Patched in every test; never called live
    in CI. Raises on missing credentials or a login failure; callers translate any exception
    raised here into status="auth_error" and never propagate it."""
    if not settings.imap_username or not settings.imap_password_encrypted:
        raise imaplib.IMAP4.error("IMAP mailbox not configured: missing username or password")
    password = crypto.decrypt(settings.imap_password_encrypted)
    timeout = current_app.config.get("IMAP_TIMEOUT_SECONDS", _DEFAULT_IMAP_TIMEOUT_SECONDS)
    conn = imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port, timeout=timeout)
    try:
        conn.login(settings.imap_username, password)
    except Exception:
        try:
            conn.logout()
        except Exception:  # best-effort close; never mask the original login failure
            _log.warning("mailbox_login_failure_close_failed", exc_info=True)
        raise
    return conn


def _safe_logout(conn: imaplib.IMAP4) -> None:
    try:
        conn.logout()
    except Exception:  # never let a logout failure mask the real result
        _log.warning("mailbox_logout_failed", exc_info=True)


def fetch_new_messages(settings: EmailIntakeSettings) -> MailboxFetch:
    """Never raises. A `_connect` (login) failure reports status="auth_error"; any failure
    after that (select/search/fetch/parse) reports status="error" with the message. Both
    return zero messages; the connection, once established, is always logged out."""
    try:
        conn = _connect(settings)
    except Exception as exc:
        _log.warning("mailbox_auth_error", error=str(exc))
        # Preserve the prior watermark: Task 3 writes last_uid/uidvalidity back to the
        # settings row unconditionally, so returning None here would wipe it on every
        # transient failure and silently skip mail that arrived during the outage.
        return MailboxFetch(
            messages=[],
            last_uid=settings.imap_last_uid,
            uidvalidity=settings.imap_uidvalidity,
            status="auth_error",
            error=str(exc),
        )

    try:
        return _fetch_new_messages(conn, settings)
    except Exception as exc:
        _log.warning("mailbox_fetch_error", error=str(exc))
        return MailboxFetch(
            messages=[],
            last_uid=settings.imap_last_uid,
            uidvalidity=settings.imap_uidvalidity,
            status="error",
            error=str(exc),
        )
    finally:
        _safe_logout(conn)


def _fetch_new_messages(conn: imaplib.IMAP4, settings: EmailIntakeSettings) -> MailboxFetch:
    typ, _data = conn.select(settings.imap_folder, readonly=True)
    if typ != "OK":
        raise imaplib.IMAP4.error(f"SELECT {settings.imap_folder!r} failed: {typ}")

    uidvalidity = _read_uidvalidity(conn)

    if settings.imap_uidvalidity is None or uidvalidity != settings.imap_uidvalidity:
        # First connect or a UIDVALIDITY change (mailbox was recreated/rebuilt server-side):
        # seed the watermark to the current max UID and ingest no history.
        seeded = _max_uid(conn)
        return MailboxFetch(
            messages=[], last_uid=seeded, uidvalidity=uidvalidity, status="ok", error=None
        )

    last_uid = settings.imap_last_uid or 0
    candidate_uids = _search_uids(conn, f"UID {last_uid + 1}:*")
    new_uids = sorted(uid for uid in candidate_uids if uid > last_uid)

    messages: list[ParsedInbound] = []
    high_water = last_uid
    for uid in new_uids:
        raw = _fetch_raw(conn, uid)
        if raw is None:
            continue
        messages.append(_parse_message(uid, raw))
        high_water = max(high_water, uid)

    return MailboxFetch(
        messages=messages, last_uid=high_water, uidvalidity=uidvalidity, status="ok", error=None
    )


def test_connection(settings: EmailIntakeSettings) -> tuple[bool, str | None]:
    """Attempt a login + folder select; used by the settings "Test connection" button. Never
    raises -- reports (ok, error)."""
    try:
        conn = _connect(settings)
    except Exception as exc:
        return False, str(exc)

    try:
        typ, _data = conn.select(settings.imap_folder, readonly=True)
        if typ != "OK":
            return False, f"could not open folder {settings.imap_folder!r}"
        return True, None
    except Exception as exc:
        return False, str(exc)
    finally:
        _safe_logout(conn)


def _read_uidvalidity(conn: imaplib.IMAP4) -> int:
    _typ, data = conn.response("UIDVALIDITY")
    if not data or data[0] is None:
        return 0
    return int(data[0])


def _max_uid(conn: imaplib.IMAP4) -> int:
    uids = _search_uids(conn, "ALL")
    return max(uids) if uids else 0


def _search_uids(conn: imaplib.IMAP4, criteria: str) -> list[int]:
    typ, data = conn.uid("SEARCH", criteria)
    if typ != "OK" or not data:
        return []
    raw = data[0]
    if not raw:
        return []
    text = raw.decode() if isinstance(raw, bytes) else str(raw)
    return [int(token) for token in text.split()]


def _fetch_raw(conn: imaplib.IMAP4, uid: int) -> bytes | None:
    typ, data = conn.uid("FETCH", str(uid), "(RFC822)")
    if typ != "OK":
        return None
    for part in data:
        if isinstance(part, tuple) and len(part) == 2:
            payload = part[1]
            if isinstance(payload, bytes):
                return payload
    return None


def _parse_message(uid: int, raw: bytes) -> ParsedInbound:
    msg = message_from_bytes(raw)
    from_addr, _domain = parse_address(msg.get("From", ""))
    return ParsedInbound(
        uid=uid,
        from_field=from_addr,
        subject=_decode_subject(msg),
        body_text=_extract_body(msg),
        received_at=_parse_received_at(msg),
    )


def _decode_subject(msg: Message) -> str:
    raw = msg.get("Subject", "")
    if not raw:
        return ""
    decoded_parts: list[str] = []
    for value, charset in decode_header(raw):
        if isinstance(value, bytes):
            try:
                decoded_parts.append(value.decode(charset or "utf-8", errors="replace"))
            except LookupError:
                decoded_parts.append(value.decode("utf-8", errors="replace"))
        else:
            decoded_parts.append(value)
    return "".join(decoded_parts)


def _extract_body(msg: Message) -> str:
    plain: str | None = None
    html_body: str | None = None
    parts: list[Message] = list(msg.walk()) if msg.is_multipart() else [msg]
    for part in parts:
        if part.is_multipart():
            continue
        content_type = part.get_content_type()
        if content_type == "text/plain" and plain is None:
            plain = _decode_part(part)
        elif content_type == "text/html" and html_body is None:
            html_body = _decode_part(part)
    if plain is not None:
        return plain
    if html_body is not None:
        return _html_to_text(html_body)
    return ""


def _decode_part(part: Message) -> str:
    payload: Any = part.get_payload(decode=True)
    if isinstance(payload, bytes):
        charset = part.get_content_charset() or "utf-8"
        try:
            return payload.decode(charset, errors="replace")
        except LookupError:
            return payload.decode("utf-8", errors="replace")
    return ""


def _html_to_text(html_body: str) -> str:
    """Not a full HTML parser -- just enough to make an HTML-only inbound email readable when
    there is no text/plain part: drop <script>/<style> blocks, strip tags, unescape entities,
    collapse whitespace."""
    text = _SCRIPT_STYLE_RE.sub(" ", html_body)
    text = _TAG_RE.sub(" ", text)
    text = unescape(text)
    text = _WHITESPACE_RE.sub(" ", text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _parse_received_at(msg: Message) -> datetime:
    raw_date = msg.get("Date")
    if raw_date:
        try:
            parsed = parsedate_to_datetime(raw_date)
        except (TypeError, ValueError):
            parsed = None
        if parsed is not None:
            if parsed.tzinfo is not None:
                return parsed.astimezone(UTC).replace(tzinfo=None)
            return parsed
    return datetime.now(UTC).replace(tzinfo=None)
