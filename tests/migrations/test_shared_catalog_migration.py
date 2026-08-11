"""Unit test for jae.jobs.overlay.backfill_shared_catalog — the shared-catalog data collapse. Runs
against an ISOLATED, legacy-shaped in-memory SQLite schema (the app DB is already migrated past
job.user_id by conftest), asserting the collapse/repoint/overlay/promotion + idempotency."""

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from jae.jobs.overlay import backfill_shared_catalog

# --- Legacy-shaped DDL (job STILL has user_id + per-user columns; job_user_state is the new shape).

_LEGACY_DDL = [
    """
    CREATE TABLE job (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        dedup_hash VARCHAR(64) NOT NULL,
        company TEXT,
        title TEXT,
        review_status VARCHAR(16) NOT NULL,
        role_type_id INTEGER,
        deterministic_score INTEGER,
        deterministic_breakdown JSON,
        ai_score INTEGER,
        ai_explanation TEXT,
        ai_strengths JSON,
        ai_concerns JSON,
        ai_flags JSON,
        scored_at DATETIME,
        discovered_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL,
        location_is_us BOOLEAN
    )
    """,
    """
    CREATE TABLE job_user_state (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        job_id INTEGER NOT NULL,
        review_status VARCHAR(16) NOT NULL DEFAULT 'new',
        role_type_id INTEGER,
        deterministic_score INTEGER,
        deterministic_breakdown JSON,
        ai_score INTEGER,
        ai_explanation TEXT,
        ai_strengths JSON,
        ai_concerns JSON,
        ai_flags JSON,
        scored_at DATETIME,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL,
        UNIQUE (user_id, job_id)
    )
    """,
    "CREATE TABLE application (id INTEGER PRIMARY KEY, user_id INTEGER, job_id INTEGER)",
    "CREATE TABLE notification_log (id INTEGER PRIMARY KEY, job_id INTEGER)",
    "CREATE TABLE job_source ("
    'id INTEGER PRIMARY KEY, user_id INTEGER, "key" VARCHAR(128), source_type VARCHAR(32))',
]


def _seed(conn: Connection) -> None:
    for ddl in _LEGACY_DDL:
        conn.execute(text(ddl))
    ts = "2026-01-01 00:00:00"
    # Four legacy job rows across 2 users. dedup_hash 'shared' is held by BOTH users (ids 1 & 2 ->
    # canonical MIN id 1); 'u1only'/'u2only' are distinct. location_is_us: NULL on the canonical
    # shared row, TRUE on its non-canonical sibling (folds onto the canonical).
    jobs = [
        # id, user_id, hash,      review,      role, det, ai,   loc
        (1, 1, "shared", "tracked", 7, 80, 90, None),
        (2, 2, "shared", "rejected", None, 40, None, 1),
        (3, 1, "u1only", "new", None, None, None, 0),
        (4, 2, "u2only", "tracked", None, 55, None, None),
    ]
    for jid, uid, h, review, role, det, ai, loc in jobs:
        conn.execute(
            text(
                "INSERT INTO job (id, user_id, dedup_hash, company, title, review_status, "
                "role_type_id, deterministic_score, ai_score, discovered_at, updated_at, "
                "location_is_us) VALUES (:id, :uid, :h, 'Co', 'T', :review, :role, :det, :ai, "
                ":ts, :ts, :loc)"
            ),
            {
                "id": jid,
                "uid": uid,
                "h": h,
                "review": review,
                "role": role,
                "det": det,
                "ai": ai,
                "ts": ts,
                "loc": loc,
            },
        )
    # An application + notification_log each referencing a NON-canonical job id (2 -> canonical 1),
    # plus ones already on canonical rows (should stay put).
    conn.execute(text("INSERT INTO application (id, user_id, job_id) VALUES (1, 2, 2)"))
    conn.execute(text("INSERT INTO application (id, user_id, job_id) VALUES (2, 1, 3)"))
    conn.execute(text("INSERT INTO notification_log (id, job_id) VALUES (1, 2)"))
    conn.execute(text("INSERT INTO notification_log (id, job_id) VALUES (2, 4)"))
    # job_source: user-owned promoted/deduped/dropped against a pre-existing global row.
    conn.execute(
        text(
            'INSERT INTO job_source (id, user_id, "key", source_type) VALUES '
            "(1, 1, 'acme', 'greenhouse'),"  # promote (no global rival)
            "(2, 2, 'acme', 'greenhouse'),"  # dup of id 1 -> deleted
            "(3, NULL, 'globex', 'lever'),"  # already global -> unchanged
            "(4, 1, 'globex', 'lever')"
        )  # collides with global id 3 -> deleted
    )


def _scalar(conn: Connection, sql: str) -> object:
    return conn.execute(text(sql)).scalar()


def test_backfill_collapses_repoints_and_is_idempotent() -> None:
    engine = create_engine("sqlite://")
    with engine.connect() as conn:
        _seed(conn)

        backfill_shared_catalog(conn)

        # 1. Exactly one job row per dedup_hash survives, and it is the MIN id.
        survivors = [r[0] for r in conn.execute(text("SELECT id FROM job ORDER BY id")).all()]
        assert survivors == [1, 3, 4]
        assert _scalar(conn, "SELECT COUNT(*) FROM job WHERE id = 2") == 0

        # 2. One overlay row per (user, original job), pointing at the canonical id, carrying the
        #    original review_status/scores.
        rows = conn.execute(
            text(
                "SELECT user_id, job_id, review_status, deterministic_score, ai_score "
                "FROM job_user_state ORDER BY user_id, job_id"
            )
        ).all()
        assert [tuple(r) for r in rows] == [
            (1, 1, "tracked", 80, 90),  # legacy job 1 (user 1, shared -> canonical 1)
            (1, 3, "new", None, None),  # legacy job 3 (user 1, u1only)
            (2, 1, "rejected", 40, None),  # legacy job 2 (user 2, shared -> canonical 1)
            (2, 4, "tracked", 55, None),  # legacy job 4 (user 2, u2only)
        ]

        # 3. location_is_us folded onto the canonical shared row (non-null sibling wins).
        assert _scalar(conn, "SELECT location_is_us FROM job WHERE id = 1") == 1

        # 4. Child FKs repointed to canonical; nothing left dangling at deleted id 2.
        assert _scalar(conn, "SELECT job_id FROM application WHERE id = 1") == 1
        assert _scalar(conn, "SELECT job_id FROM application WHERE id = 2") == 3
        assert _scalar(conn, "SELECT job_id FROM notification_log WHERE id = 1") == 1
        assert _scalar(conn, "SELECT job_id FROM notification_log WHERE id = 2") == 4

        # 5. No orphans: every referenced job_id exists in the collapsed catalog.
        for tbl in ("application", "notification_log", "job_user_state"):
            assert (
                _scalar(
                    conn,
                    f"SELECT COUNT(*) FROM {tbl} WHERE job_id NOT IN (SELECT id FROM job)",
                )
                == 0
            )

        # 6. job_source promoted to global, deduped on (key, source_type).
        srcs = conn.execute(text('SELECT id, user_id, "key" FROM job_source ORDER BY id')).all()
        assert [tuple(s) for s in srcs] == [(1, None, "acme"), (3, None, "globex")]

        # 7. Idempotent: a second run changes nothing (no duplicate overlay rows / re-repoints).
        backfill_shared_catalog(conn)
        assert _scalar(conn, "SELECT COUNT(*) FROM job") == 3
        assert _scalar(conn, "SELECT COUNT(*) FROM job_user_state") == 4
        assert _scalar(conn, "SELECT COUNT(*) FROM job_source") == 2
        assert _scalar(conn, "SELECT job_id FROM application WHERE id = 1") == 1
        assert _scalar(conn, "SELECT location_is_us FROM job WHERE id = 1") == 1
