"""Tests for the Slack notifier -- encrypted webhook, masked hint, mockable `_post` seam.
No live HTTP: every send-path test patches `notifier._post`."""

import json
from unittest.mock import MagicMock, patch

import requests
from flask import Flask

from jae.core import crypto
from jae.core.models import NotificationChannel
from jae.notifications import notifier

_WEBHOOK = "https://hooks.slack.com/services/T000AAA/B111BBB/abcdefghijklmnopqrstuvwx"


def _channel(webhook_url: str = _WEBHOOK, channel_type: str = "slack") -> NotificationChannel:
    encrypted, hint = notifier.encrypt_slack_config(webhook_url)
    return NotificationChannel(
        user_id=1, type=channel_type, config_encrypted=encrypted, config_hint=hint
    )


def test_encrypt_slack_config_round_trips_via_crypto(app: Flask) -> None:
    with app.app_context():
        encrypted, _hint = notifier.encrypt_slack_config(_WEBHOOK)
        decrypted = json.loads(crypto.decrypt(encrypted))
        assert decrypted == {"webhook_url": _WEBHOOK}


def test_encrypt_slack_config_hint_masks_the_url(app: Flask) -> None:
    with app.app_context():
        _encrypted, hint = notifier.encrypt_slack_config(_WEBHOOK)
        assert hint != _WEBHOOK
        assert "T000AAA" not in hint
        assert "B111BBB" not in hint
        # The webhook's *path* is the secret -- no suffix of it is safe to show, so the hint
        # carries no part of the URL at all, not even a short tail.
        assert "stuvwx" not in hint
        assert hint == "slack webhook ••••"


def test_slack_notifier_send_success_posts_text_payload(app: Flask) -> None:
    with app.app_context():
        channel = _channel()
        fake_response = MagicMock(status_code=200)
        with patch("jae.notifications.notifier._post", return_value=fake_response) as mock_post:
            ok, err = notifier.SlackNotifier().send(channel, "hello world")

        assert (ok, err) == (True, None)
        mock_post.assert_called_once_with(_WEBHOOK, {"text": "hello world"})


def test_slack_notifier_send_non_200_returns_false_with_message(app: Flask) -> None:
    with app.app_context():
        channel = _channel()
        fake_response = MagicMock(status_code=500)
        with patch("jae.notifications.notifier._post", return_value=fake_response):
            ok, err = notifier.SlackNotifier().send(channel, "hello world")

        assert ok is False
        assert err is not None
        assert "500" in err
        assert _WEBHOOK not in err


def test_slack_notifier_send_never_raises_when_post_raises(app: Flask) -> None:
    with app.app_context():
        channel = _channel()
        with patch("jae.notifications.notifier._post", side_effect=RuntimeError("boom")):
            ok, err = notifier.SlackNotifier().send(channel, "hello world")

        assert ok is False
        # Never the raw exception string -- see
        # test_slack_notifier_send_error_never_leaks_the_webhook_url for why.
        assert err == "RuntimeError"


def test_slack_notifier_send_error_never_leaks_the_webhook_url(app: Flask) -> None:
    """CRITICAL: requests exceptions embed the full request URL in their message, and the
    webhook URL's path IS the secret -- str(exc) must never be returned, since it reaches both
    POST /api/channels/<id>/test's JSON response and the notification_log.error column."""
    with app.app_context():
        channel = _channel()
        secret_path = _WEBHOOK.rsplit("/services/", 1)[-1]  # "T000AAA/B111BBB/abc...uvwx"
        connection_error = requests.exceptions.ConnectionError(
            f"HTTPSConnectionPool: Failed to establish a new connection to {_WEBHOOK}"
        )
        with patch("jae.notifications.notifier._post", side_effect=connection_error):
            ok, err = notifier.SlackNotifier().send(channel, "hello world")

        assert ok is False
        assert err is not None
        assert _WEBHOOK not in err
        assert secret_path not in err
        assert "T000AAA" not in err
        assert "B111BBB" not in err


def test_slack_notifier_send_never_raises_on_bad_ciphertext(app: Flask) -> None:
    with app.app_context():
        channel = NotificationChannel(
            user_id=1, type="slack", config_encrypted="not-valid-ciphertext", config_hint="...x"
        )
        ok, err = notifier.SlackNotifier().send(channel, "hello world")

        assert ok is False
        assert err is not None


def test_send_to_channel_dispatches_slack(app: Flask) -> None:
    with app.app_context():
        channel = _channel()
        fake_response = MagicMock(status_code=200)
        with patch("jae.notifications.notifier._post", return_value=fake_response) as mock_post:
            ok, err = notifier.send_to_channel(channel, "hi")

        assert (ok, err) == (True, None)
        mock_post.assert_called_once()


def test_send_to_channel_unsupported_type_returns_false(app: Flask) -> None:
    with app.app_context():
        channel = _channel(channel_type="telegram")
        with patch("jae.notifications.notifier._post") as mock_post:
            ok, err = notifier.send_to_channel(channel, "hi")

        assert ok is False
        assert err is not None
        mock_post.assert_not_called()


def test_test_ping_sends_the_ping_text(app: Flask) -> None:
    with app.app_context():
        channel = _channel()
        fake_response = MagicMock(status_code=200)
        with patch("jae.notifications.notifier._post", return_value=fake_response) as mock_post:
            ok, err = notifier.test_ping(channel)

        assert (ok, err) == (True, None)
        mock_post.assert_called_once_with(_WEBHOOK, {"text": "JAE test ping ✅"})
