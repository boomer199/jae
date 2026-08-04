"""notify_urgent_emails defaults True and is togglable via the notification-settings API."""

from flask.testing import FlaskClient


def _auth(client: FlaskClient) -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def test_default_true_and_togglable(client: FlaskClient) -> None:
    h = _auth(client)
    get_body = client.get("/api/notification-settings", headers=h).get_json()
    assert get_body["notify_urgent_emails"] is True

    put_body = client.put(
        "/api/notification-settings", headers=h, json={"notify_urgent_emails": False}
    ).get_json()
    assert put_body["notify_urgent_emails"] is False

    after_body = client.get("/api/notification-settings", headers=h).get_json()
    assert after_body["notify_urgent_emails"] is False
