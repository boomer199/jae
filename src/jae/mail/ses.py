"""Best-effort AWS SES sender: reads sender+region from config, sends through the `_send` seam
tests patch. Sending is disabled (logged + skipped, no boto3 client, no network) whenever
SES_SENDER is unset -- which is the case under pytest, so tests never touch SES."""

import structlog
from flask import current_app

_log = structlog.get_logger("jae.mail")


def _send(sender: str, region: str, to: str, subject: str, html: str, text: str) -> str:
    """The only network seam this module has -- tests patch this, never a live SES call. Builds
    the SES client lazily so an unconfigured (disabled) app never imports/constructs boto3."""
    import boto3

    client = boto3.client("ses", region_name=region)
    response = client.send_email(
        Source=sender,
        Destination={"ToAddresses": [to]},
        Message={
            "Subject": {"Data": subject, "Charset": "UTF-8"},
            "Body": {
                "Text": {"Data": text, "Charset": "UTF-8"},
                "Html": {"Data": html, "Charset": "UTF-8"},
            },
        },
    )
    return str(response.get("MessageId", ""))


def send_email(to: str, subject: str, html: str, text: str) -> bool:
    """Send one email best-effort; True on success. Returns False (and logs) when SES is
    disabled or the send raises -- callers never let a mail failure break the request."""
    sender = str(current_app.config.get("SES_SENDER") or "")
    if not sender:
        _log.info("email_disabled", to=to, subject=subject)
        return False
    region = str(current_app.config.get("SES_REGION") or "us-east-1")
    try:
        message_id = _send(sender, region, to, subject, html, text)
    except Exception as exc:  # never raise -- a mail failure must not break the request
        _log.warning("email_send_failed", to=to, subject=subject, error=type(exc).__name__)
        return False
    _log.info("email_sent", to=to, subject=subject, message_id=message_id)
    return True
