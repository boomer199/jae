"""Tests for request logging via structlog."""

from flask.testing import FlaskClient
from structlog.testing import capture_logs


def test_requests_are_logged(client: FlaskClient) -> None:
    with capture_logs() as logs:
        client.get("/definitely-not-a-route")
    events = [e for e in logs if e["event"] == "request"]
    assert events, f"no 'request' event captured, got: {logs}"
    assert events[0]["status"] == 404
    assert events[0]["method"] == "GET"
    assert events[0]["path"] == "/definitely-not-a-route"
