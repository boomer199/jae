"""Tests for the Phase 5a automation API: GET/PUT /api/budget, GET/PUT /api/schedule
(validated run_times/timezone), and GET /api/spend/status; all jwt + user-scoped.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _user_id(app: Any, email: str) -> int:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        return db.session.query(User).filter_by(email=email).one().id


def _add_spend(app: Any, user_id: int, cost_usd: float, *, when: datetime | None = None) -> None:
    from jae.core.models import SpendLog
    from jae.extensions import db

    with app.app_context():
        row = SpendLog(
            user_id=user_id, source="ai_scoring", model="claude-haiku-4-5", cost_usd=cost_usd
        )
        if when is not None:
            row.created_at = when
        db.session.add(row)
        db.session.commit()


# ---------------------------------------------------------------------------
# GET/PUT /api/budget
# ---------------------------------------------------------------------------


def test_get_budget_lazily_creates_with_defaults(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.get("/api/budget", headers=h).get_json()
    assert body["monthly_budget_usd"] == 0
    assert body["hard_stop"] is True
    assert body["alert_threshold_pct"] == 80
    assert body["updated_at"] is not None


def test_put_budget_updates_fields(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/budget", headers=h)  # lazily create first
    resp = client.put(
        "/api/budget",
        headers=h,
        json={"monthly_budget_usd": 25.5, "hard_stop": False, "alert_threshold_pct": 60},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["monthly_budget_usd"] == 25.5
    assert body["hard_stop"] is False
    assert body["alert_threshold_pct"] == 60

    refetched = client.get("/api/budget", headers=h).get_json()
    assert refetched["monthly_budget_usd"] == 25.5
    assert refetched["hard_stop"] is False
    assert refetched["alert_threshold_pct"] == 60


def test_put_budget_rejects_negative_amount(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/budget", headers=h, json={"monthly_budget_usd": -5})
    assert resp.status_code == 422


def test_put_budget_rejects_out_of_range_alert_threshold(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/budget", headers=h, json={"alert_threshold_pct": 150})
    assert resp.status_code == 422


def test_budget_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/budget").status_code == 401


def test_budget_is_isolated_per_user(client: FlaskClient) -> None:
    h1 = _auth(client, "budget-user-1@example.com")
    h2 = _auth(client, "budget-user-2@example.com")
    client.put("/api/budget", headers=h1, json={"monthly_budget_usd": 40})

    body1 = client.get("/api/budget", headers=h1).get_json()
    body2 = client.get("/api/budget", headers=h2).get_json()
    assert body1["monthly_budget_usd"] == 40
    assert body2["monthly_budget_usd"] == 0


# ---------------------------------------------------------------------------
# GET/PUT /api/schedule
# ---------------------------------------------------------------------------


def test_get_schedule_lazily_creates_with_defaults(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.get("/api/schedule", headers=h).get_json()
    assert body["enabled"] is False
    assert body["run_times"] == ["07:00", "19:00"]
    assert body["timezone"] == "UTC"
    assert body["last_run_at"] is None
    assert body["last_status"] is None


def test_put_schedule_updates_fields(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/schedule", headers=h)  # lazily create first
    resp = client.put(
        "/api/schedule",
        headers=h,
        json={"enabled": True, "run_times": ["06:30", "22:00"], "timezone": "America/New_York"},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["enabled"] is True
    assert body["run_times"] == ["06:30", "22:00"]
    assert body["timezone"] == "America/New_York"


def test_put_schedule_rejects_malformed_run_time(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/schedule", headers=h, json={"run_times": ["7:00"]})
    assert resp.status_code == 422


def test_put_schedule_rejects_out_of_range_run_time(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/schedule", headers=h, json={"run_times": ["99:99"]})
    assert resp.status_code == 422


def test_put_schedule_rejects_unknown_timezone(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/schedule", headers=h, json={"timezone": "Not/AZone"})
    assert resp.status_code == 422


def test_schedule_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/schedule").status_code == 401


def test_schedule_is_isolated_per_user(client: FlaskClient) -> None:
    h1 = _auth(client, "sched-user-1@example.com")
    h2 = _auth(client, "sched-user-2@example.com")
    client.put("/api/schedule", headers=h1, json={"enabled": True})

    body1 = client.get("/api/schedule", headers=h1).get_json()
    body2 = client.get("/api/schedule", headers=h2).get_json()
    assert body1["enabled"] is True
    assert body2["enabled"] is False


# ---------------------------------------------------------------------------
# GET /api/spend/status
# ---------------------------------------------------------------------------


def test_spend_status_defaults_before_any_spend(client: FlaskClient) -> None:
    h = _auth(client, "status-defaults@example.com")
    body = client.get("/api/spend/status", headers=h).get_json()
    assert body["month_to_date_usd"] == 0
    assert body["budget_usd"] == 0
    assert body["remaining_usd"] == 0
    assert body["hard_stop"] is True
    assert body["alert_threshold_pct"] == 80
    assert body["over_threshold"] is False
    assert body["scheduling_enabled"] is False
    assert body["last_run_at"] is None
    assert body["last_status"] is None


def test_spend_status_computes_month_to_date_and_remaining(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "status-math@example.com")
    uid = _user_id(app, "status-math@example.com")
    client.put("/api/budget", headers=h, json={"monthly_budget_usd": 20.0})

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    _add_spend(app, uid, 7.5)  # this month (default created_at = now)
    _add_spend(app, uid, 100.0, when=month_start - timedelta(days=1))  # last month, excluded

    body = client.get("/api/spend/status", headers=h).get_json()
    assert body["month_to_date_usd"] == 7.5
    assert body["budget_usd"] == 20.0
    assert body["remaining_usd"] == 12.5


def test_spend_status_over_threshold_flag(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "status-threshold@example.com")
    uid = _user_id(app, "status-threshold@example.com")
    client.put(
        "/api/budget", headers=h, json={"monthly_budget_usd": 10.0, "alert_threshold_pct": 50}
    )
    _add_spend(app, uid, 6.0)  # 60% of budget >= 50% threshold

    body = client.get("/api/spend/status", headers=h).get_json()
    assert body["over_threshold"] is True


def test_spend_status_reflects_scheduling_state(client: FlaskClient) -> None:
    h = _auth(client, "status-sched@example.com")
    client.put("/api/schedule", headers=h, json={"enabled": True})

    body = client.get("/api/spend/status", headers=h).get_json()
    assert body["scheduling_enabled"] is True


def test_spend_status_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/spend/status").status_code == 401


def test_spend_status_is_isolated_per_user(client: FlaskClient, app: Any) -> None:
    h1 = _auth(client, "status-user-1@example.com")
    h2 = _auth(client, "status-user-2@example.com")
    uid1 = _user_id(app, "status-user-1@example.com")
    client.put("/api/budget", headers=h1, json={"monthly_budget_usd": 20.0})
    _add_spend(app, uid1, 5.0)

    body1 = client.get("/api/spend/status", headers=h1).get_json()
    body2 = client.get("/api/spend/status", headers=h2).get_json()
    assert body1["month_to_date_usd"] == 5.0
    assert body2["month_to_date_usd"] == 0
