"""Tests for the Phase 5b notifications API: favorites (GET/POST/DELETE), watch-rules
(CRUD + preview), and notification channels (CRUD + test-ping); all jwt + user-scoped, and
the Slack webhook must never appear in any response."""

import json
from typing import Any

import pytest
from flask.testing import FlaskClient

from jae.core import crypto

_WEBHOOK = "https://hooks.slack.com/services/T000AAA/B111BBB/abcdefghijklmnopqrstuvwx"


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_job_source(app: Any, *, user_id: int | None = None, key: str = "acme") -> int:
    from jae.core.models import JobSource
    from jae.extensions import db

    with app.app_context():
        source = JobSource(user_id=user_id, key=key, source_type="greenhouse", config={})
        db.session.add(source)
        db.session.commit()
        return source.id


def _create_channel(
    client: FlaskClient, headers: dict[str, str], **overrides: Any
) -> dict[str, Any]:
    body = {"type": "slack", "webhook_url": _WEBHOOK}
    body.update(overrides)
    resp = client.post("/api/channels", headers=headers, json=body)
    assert resp.status_code == 201
    result: dict[str, Any] = resp.get_json()
    return result


# ---------------------------------------------------------------------------
# favorites
# ---------------------------------------------------------------------------


def test_list_favorites_empty(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/favorites", headers=h).get_json() == []


def test_add_and_list_favorite(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/favorites", headers=h, json={"company": "Acme"})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["company"] == "Acme"
    assert body["job_source_id"] is None
    assert body["id"] is not None

    listed = client.get("/api/favorites", headers=h).get_json()
    assert [f["company"] for f in listed] == ["Acme"]


def test_add_favorite_with_own_job_source(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    source_id = _make_job_source(app, user_id=None)  # global source
    resp = client.post(
        "/api/favorites", headers=h, json={"company": "Acme", "job_source_id": source_id}
    )
    assert resp.status_code == 201
    assert resp.get_json()["job_source_id"] == source_id


def test_add_favorite_with_foreign_job_source_422(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    # Create a source scoped to user b via their own favorite-with-source, then user a
    # references it -- but sources aren't user-creatable via this API, so seed one directly
    # scoped to b.
    from jae.core.models import User
    from jae.extensions import db

    with app.app_context():
        user_b = db.session.query(User).filter_by(email="b@example.com").one()
        source_id = _make_job_source(app, user_id=user_b.id)

    resp = client.post(
        "/api/favorites", headers=ha, json={"company": "Acme", "job_source_id": source_id}
    )
    assert resp.status_code == 422
    assert (
        client.post(  # sanity: b's own source is fine for b
            "/api/favorites", headers=hb, json={"company": "Acme", "job_source_id": source_id}
        ).status_code
        == 201
    )


def test_add_favorite_with_unknown_job_source_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/favorites", headers=h, json={"company": "Acme", "job_source_id": 999999}
    )
    assert resp.status_code == 422


def test_add_duplicate_favorite_409(client: FlaskClient) -> None:
    h = _auth(client)
    client.post("/api/favorites", headers=h, json={"company": "Acme"})
    resp = client.post("/api/favorites", headers=h, json={"company": "Acme"})
    assert resp.status_code == 409


def test_delete_favorite(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post("/api/favorites", headers=h, json={"company": "Acme"}).get_json()
    resp = client.delete(f"/api/favorites/{created['id']}", headers=h)
    assert resp.status_code == 204
    assert client.get("/api/favorites", headers=h).get_json() == []


def test_favorite_cross_user_404_on_delete(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    created = client.post("/api/favorites", headers=ha, json={"company": "Acme"}).get_json()
    assert client.delete(f"/api/favorites/{created['id']}", headers=hb).status_code == 404


def test_favorites_isolated_per_user(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    client.post("/api/favorites", headers=ha, json={"company": "Acme"})
    assert client.get("/api/favorites", headers=hb).get_json() == []


# ---------------------------------------------------------------------------
# watch rules
# ---------------------------------------------------------------------------


def test_list_watch_rules_empty(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/watch-rules", headers=h).get_json() == []


def test_create_and_list_watch_rule(client: FlaskClient) -> None:
    h = _auth(client)
    channel = _create_channel(client, h)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [channel["id"]],
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["name"] == "Rust roles"
    assert body["title_keywords"] == ["rust"]
    assert body["description_keywords"] == ["distributed"]
    assert body["scope"] == "all"
    assert body["channel_ids"] == [channel["id"]]
    assert body["is_active"] is True

    listed = client.get("/api/watch-rules", headers=h).get_json()
    assert [r["id"] for r in listed] == [body["id"]]


def test_create_watch_rule_empty_title_keywords_matches_all_titles(client: FlaskClient) -> None:
    """An empty title_keywords list is now valid -- it means "match any title" (see
    match.matches), so long as the description side still hits."""
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Any title rule",
            "title_keywords": [],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["title_keywords"] == []


def test_create_watch_rule_empty_description_keywords_matches_all_descriptions(
    client: FlaskClient,
) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Any description rule",
            "title_keywords": ["rust"],
            "description_keywords": [],
            "scope": "all",
            "channel_ids": [],
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["description_keywords"] == []


def test_create_watch_rule_omitted_keywords_default_to_empty_lists(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={"name": "Match all rule", "scope": "all", "channel_ids": []},
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["title_keywords"] == []
    assert body["description_keywords"] == []


def test_create_watch_rule_blank_keywords_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Bad rule",
            "title_keywords": ["   "],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    )
    assert resp.status_code == 422


def test_create_watch_rule_bad_scope_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Bad rule",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "everywhere",
            "channel_ids": [],
        },
    )
    assert resp.status_code == 422


def test_create_watch_rule_foreign_channel_id_422(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    channel_b = _create_channel(client, hb)
    resp = client.post(
        "/api/watch-rules",
        headers=ha,
        json={
            "name": "Bad rule",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [channel_b["id"]],
        },
    )
    assert resp.status_code == 422


def test_create_watch_rule_unknown_channel_id_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Bad rule",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [999999],
        },
    )
    assert resp.status_code == 422


def test_put_watch_rule_updates_fields(client: FlaskClient) -> None:
    h = _auth(client)
    channel = _create_channel(client, h)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    resp = client.put(
        f"/api/watch-rules/{created['id']}",
        headers=h,
        json={"is_active": False, "channel_ids": [channel["id"]]},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["is_active"] is False
    assert body["channel_ids"] == [channel["id"]]
    assert body["name"] == "Rust roles"  # untouched


def test_put_watch_rule_foreign_channel_id_422(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    channel_b = _create_channel(client, hb)
    created = client.post(
        "/api/watch-rules",
        headers=ha,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    resp = client.put(
        f"/api/watch-rules/{created['id']}",
        headers=ha,
        json={"channel_ids": [channel_b["id"]]},
    )
    assert resp.status_code == 422


def test_put_watch_rule_bad_scope_422(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    resp = client.put(f"/api/watch-rules/{created['id']}", headers=h, json={"scope": "nowhere"})
    assert resp.status_code == 422


def test_create_watch_rule_with_location_filter_us_round_trips(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "US rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
            "location_filter": "us",
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["location_filter"] == "us"

    listed = client.get("/api/watch-rules", headers=h).get_json()
    assert listed[0]["location_filter"] == "us"


def test_create_watch_rule_without_location_filter_defaults_to_none(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["location_filter"] is None


def test_create_watch_rule_bad_location_filter_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Bad rule",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
            "location_filter": "canada",
        },
    )
    assert resp.status_code == 422


def test_put_watch_rule_sets_and_clears_location_filter(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()
    assert created["location_filter"] is None

    set_resp = client.put(
        f"/api/watch-rules/{created['id']}", headers=h, json={"location_filter": "us"}
    )
    assert set_resp.status_code == 200
    assert set_resp.get_json()["location_filter"] == "us"

    clear_resp = client.put(
        f"/api/watch-rules/{created['id']}", headers=h, json={"location_filter": None}
    )
    assert clear_resp.status_code == 200
    assert clear_resp.get_json()["location_filter"] is None


def test_put_watch_rule_bad_location_filter_422(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    resp = client.put(
        f"/api/watch-rules/{created['id']}", headers=h, json={"location_filter": "eu"}
    )
    assert resp.status_code == 422


_ADVANCED_TREE = {
    "op": "and",
    "children": [
        {
            "op": "or",
            "children": [
                {"field": "title", "contains": "engineer"},
                {"field": "title", "contains": "developer"},
            ],
        },
        {"field": "description", "contains": "python"},
    ],
}


def test_create_watch_rule_with_advanced_conditions_round_trips(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Advanced rule",
            "scope": "all",
            "channel_ids": [],
            "advanced_conditions": _ADVANCED_TREE,
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["advanced_conditions"] == _ADVANCED_TREE

    listed = client.get("/api/watch-rules", headers=h).get_json()
    assert listed[0]["advanced_conditions"] == _ADVANCED_TREE


def test_create_watch_rule_without_advanced_conditions_defaults_to_none(
    client: FlaskClient,
) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Simple rule",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["advanced_conditions"] is None


def test_create_watch_rule_bad_advanced_field_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Bad rule",
            "scope": "all",
            "channel_ids": [],
            "advanced_conditions": {"field": "salary", "contains": "high"},
        },
    )
    assert resp.status_code == 422


def test_create_watch_rule_bad_advanced_op_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Bad rule",
            "scope": "all",
            "channel_ids": [],
            "advanced_conditions": {
                "op": "nand",
                "children": [{"field": "title", "contains": "x"}],
            },
        },
    )
    assert resp.status_code == 422


def test_create_watch_rule_too_deep_advanced_tree_422(client: FlaskClient) -> None:
    h = _auth(client)
    # Groups nested 4 levels deep (root -> group -> group -> leaf would be level-4 children).
    too_deep = {
        "op": "and",
        "children": [
            {
                "op": "or",
                "children": [
                    {
                        "op": "and",
                        "children": [{"field": "title", "contains": "x"}],
                    }
                ],
            }
        ],
    }
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Deep rule",
            "scope": "all",
            "channel_ids": [],
            "advanced_conditions": too_deep,
        },
    )
    assert resp.status_code == 422


def test_create_watch_rule_empty_group_children_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Empty group rule",
            "scope": "all",
            "channel_ids": [],
            "advanced_conditions": {"op": "and", "children": []},
        },
    )
    assert resp.status_code == 422


def test_put_watch_rule_sets_and_clears_advanced_conditions(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={"name": "Rule", "scope": "all", "channel_ids": []},
    ).get_json()
    assert created["advanced_conditions"] is None

    set_resp = client.put(
        f"/api/watch-rules/{created['id']}",
        headers=h,
        json={"advanced_conditions": _ADVANCED_TREE},
    )
    assert set_resp.status_code == 200
    assert set_resp.get_json()["advanced_conditions"] == _ADVANCED_TREE

    clear_resp = client.put(
        f"/api/watch-rules/{created['id']}", headers=h, json={"advanced_conditions": None}
    )
    assert clear_resp.status_code == 200
    assert clear_resp.get_json()["advanced_conditions"] is None


def test_watch_rule_preview_reflects_advanced_conditions(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Advanced rule",
            "scope": "all",
            "channel_ids": [],
            "advanced_conditions": _ADVANCED_TREE,
        },
    ).get_json()

    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        db.session.add(
            Job(
                dedup_hash="a1",
                company="Acme",
                title="Backend Engineer",
                description="We build in Python.",
                source_key="greenhouse",
            )
        )
        db.session.add(
            Job(
                dedup_hash="a2",
                company="Acme",
                title="Backend Engineer",
                description="We build in Go.",  # AND branch fails
                source_key="greenhouse",
            )
        )
        db.session.commit()

    resp = client.get(f"/api/watch-rules/{created['id']}/preview", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"count": 1}


def test_delete_watch_rule(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    resp = client.delete(f"/api/watch-rules/{created['id']}", headers=h)
    assert resp.status_code == 204
    assert client.get("/api/watch-rules", headers=h).get_json() == []


def test_delete_watch_rule_nulls_out_referencing_notification_logs_instead_of_500ing(
    client: FlaskClient, app: Any
) -> None:
    """Postgres enforces the NotificationLog.rule_id -> watch_rule FK (SQLite doesn't), so a
    naive delete of a rule that a NotificationLog still references 500s on prod. The delete
    handler must null out rule_id on those logs before deleting the rule -- this test asserts
    that null-first behavior directly rather than relying on a Postgres-only FK to catch a
    regression."""
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()
    channel = _create_channel(client, h)

    from jae.core.models import Job, NotificationLog, User
    from jae.extensions import db

    with app.app_context():
        user = db.session.query(User).filter_by(email="a@example.com").one()
        job = Job(dedup_hash="h-fk-test", company="Acme", title="SWE", source_key="greenhouse")
        db.session.add(job)
        db.session.flush()
        log = NotificationLog(
            user_id=user.id,
            channel_id=channel["id"],
            job_id=job.id,
            rule_id=created["id"],
            status="sent",
        )
        db.session.add(log)
        db.session.commit()
        log_id = log.id

    resp = client.delete(f"/api/watch-rules/{created['id']}", headers=h)
    assert resp.status_code == 204

    with app.app_context():
        refreshed = db.session.get(NotificationLog, log_id)
        assert refreshed is not None  # the log row survives the rule's deletion
        assert refreshed.rule_id is None  # detached, not left dangling


def test_watch_rule_cross_user_404_on_put_and_delete(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    created = client.post(
        "/api/watch-rules",
        headers=ha,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    assert (
        client.put(
            f"/api/watch-rules/{created['id']}", headers=hb, json={"is_active": False}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/watch-rules/{created['id']}", headers=hb).status_code == 404


def test_watch_rule_preview_counts_matching_active_jobs(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    created = client.post(
        "/api/watch-rules",
        headers=h,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        db.session.add(
            Job(
                dedup_hash="h1",
                company="Acme",
                title="Senior Rust Engineer",
                description="Build distributed systems in Rust.",
                source_key="greenhouse",
            )
        )
        db.session.add(
            Job(
                dedup_hash="h2",
                company="Other",
                title="Python Engineer",
                description="No match here.",
                source_key="greenhouse",
            )
        )
        db.session.commit()

    resp = client.get(f"/api/watch-rules/{created['id']}/preview", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"count": 1}


def test_watch_rule_preview_cross_user_404(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    created = client.post(
        "/api/watch-rules",
        headers=ha,
        json={
            "name": "Rust roles",
            "title_keywords": ["rust"],
            "description_keywords": ["distributed"],
            "scope": "all",
            "channel_ids": [],
        },
    ).get_json()

    assert client.get(f"/api/watch-rules/{created['id']}/preview", headers=hb).status_code == 404


# ---------------------------------------------------------------------------
# channels
# ---------------------------------------------------------------------------


def test_list_channels_empty(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/channels", headers=h).get_json() == []


def test_create_channel_response_never_has_webhook_and_stores_encrypted(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    body = _create_channel(client, h)

    assert body["type"] == "slack"
    assert body["config_hint"] != ""
    assert _WEBHOOK not in body["config_hint"]
    assert "webhook_url" not in body
    assert "config_encrypted" not in body
    assert body["is_active"] is True
    assert body["quiet_start"] is None
    assert body["quiet_end"] is None
    assert body["timezone"] == "UTC"

    raw_response_text = json.dumps(body)
    assert _WEBHOOK not in raw_response_text

    with app.app_context():
        from jae.core.models import NotificationChannel
        from jae.extensions import db

        row = db.session.get(NotificationChannel, body["id"])
        assert row is not None
        decrypted = json.loads(crypto.decrypt(row.config_encrypted))
        assert decrypted == {"webhook_url": _WEBHOOK}


def test_create_channel_missing_webhook_url_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/channels", headers=h, json={"type": "slack"})
    assert resp.status_code == 422


def test_create_channel_with_quiet_hours(client: FlaskClient) -> None:
    h = _auth(client)
    body = _create_channel(
        client, h, quiet_start="22:00", quiet_end="07:00", timezone="America/New_York"
    )
    assert body["quiet_start"] == "22:00"
    assert body["quiet_end"] == "07:00"
    assert body["timezone"] == "America/New_York"


def test_create_channel_bad_quiet_start_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/channels",
        headers=h,
        json={"type": "slack", "webhook_url": _WEBHOOK, "quiet_start": "not-a-time"},
    )
    assert resp.status_code == 422


def test_create_channel_bad_timezone_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/channels",
        headers=h,
        json={"type": "slack", "webhook_url": _WEBHOOK, "timezone": "Not/AZone"},
    )
    assert resp.status_code == 422


def test_put_channel_updates_quiet_hours_and_active(client: FlaskClient) -> None:
    h = _auth(client)
    created = _create_channel(client, h)
    resp = client.put(
        f"/api/channels/{created['id']}",
        headers=h,
        json={"quiet_start": "23:00", "quiet_end": "06:00", "is_active": False},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["quiet_start"] == "23:00"
    assert body["quiet_end"] == "06:00"
    assert body["is_active"] is False
    assert "webhook_url" not in body


def test_put_channel_new_webhook_reencrypts(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    created = _create_channel(client, h)
    new_webhook = "https://hooks.slack.com/services/TNEW/BNEW/zzzzzzzzzzzzzzzzzzzzzzzz"

    resp = client.put(
        f"/api/channels/{created['id']}", headers=h, json={"webhook_url": new_webhook}
    )
    assert resp.status_code == 200
    body = resp.get_json()
    # config_hint is a fixed, non-secret string (never derived from the webhook), so it stays
    # identical across a rotation -- only the encrypted-at-rest value below actually changes.
    assert body["config_hint"] == created["config_hint"]
    assert new_webhook not in json.dumps(body)

    with app.app_context():
        from jae.core.models import NotificationChannel
        from jae.extensions import db

        row = db.session.get(NotificationChannel, created["id"])
        assert row is not None
        decrypted = json.loads(crypto.decrypt(row.config_encrypted))
        assert decrypted == {"webhook_url": new_webhook}


def test_delete_channel(client: FlaskClient) -> None:
    h = _auth(client)
    created = _create_channel(client, h)
    resp = client.delete(f"/api/channels/{created['id']}", headers=h)
    assert resp.status_code == 204
    assert client.get("/api/channels", headers=h).get_json() == []


def test_channel_cross_user_404_on_put_delete_test(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    created = _create_channel(client, ha)

    assert (
        client.put(
            f"/api/channels/{created['id']}", headers=hb, json={"is_active": False}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/channels/{created['id']}", headers=hb).status_code == 404
    assert client.post(f"/api/channels/{created['id']}/test", headers=hb).status_code == 404


def test_post_channel_test_ping_ok(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from jae.api import channels as channels_api

    monkeypatch.setattr(channels_api.notifier, "test_ping", lambda channel: (True, None))

    h = _auth(client)
    created = _create_channel(client, h)
    resp = client.post(f"/api/channels/{created['id']}/test", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": True, "error": None}


def test_post_channel_test_ping_failure(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae.api import channels as channels_api

    monkeypatch.setattr(
        channels_api.notifier, "test_ping", lambda channel: (False, "slack webhook returned 500")
    )

    h = _auth(client)
    created = _create_channel(client, h)
    resp = client.post(f"/api/channels/{created['id']}/test", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": False, "error": "slack webhook returned 500"}
