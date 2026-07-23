"""Slack notifier: encrypts/decrypts the webhook via core.crypto behind a masked config_hint,
and sends through the module-level `_post` seam tests patch -- send() never raises."""

import json

import requests

from jae.core import crypto
from jae.core.models import NotificationChannel

_TIMEOUT = 10.0
_HINT_TEXT = "slack webhook ••••"
_TEST_PING_TEXT = "JAE test ping ✅"


def encrypt_slack_config(webhook_url: str) -> tuple[str, str]:
    """Fernet-encrypt {"webhook_url": ...} and return it alongside a fixed, non-secret hint --
    a Slack webhook's path IS the secret, so no portion of it (not even a short suffix) is safe
    to ever show back to the client."""
    encrypted = crypto.encrypt(json.dumps({"webhook_url": webhook_url}))
    return encrypted, _HINT_TEXT


def _post(url: str, payload: dict[str, str]) -> requests.Response:
    """The only network seam this module uses -- tests patch this, never live HTTP."""
    return requests.post(url, json=payload, timeout=_TIMEOUT)


class SlackNotifier:
    def send(self, channel: NotificationChannel, text: str) -> tuple[bool, str | None]:
        try:
            config = json.loads(crypto.decrypt(channel.config_encrypted))
            response = _post(str(config["webhook_url"]), {"text": text})
        except Exception as exc:  # never raise -- report the failure instead
            # Never str(exc): requests exceptions embed the full request URL, and the webhook
            # URL's path IS the secret -- that string would otherwise reach the
            # POST /api/channels/<id>/test response and notification_log.error verbatim.
            return False, type(exc).__name__
        if response.status_code == 200:
            return True, None
        return False, f"slack webhook returned {response.status_code}"


def send_to_channel(channel: NotificationChannel, text: str) -> tuple[bool, str | None]:
    """Dispatch by channel.type; only "slack" is supported in Phase 5b."""
    if channel.type == "slack":
        return SlackNotifier().send(channel, text)
    return False, f"unsupported channel type: {channel.type}"


def test_ping(channel: NotificationChannel) -> tuple[bool, str | None]:
    return send_to_channel(channel, _TEST_PING_TEXT)
