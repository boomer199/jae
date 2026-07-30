"""Tests for the migrate-sqlite command: `reencrypt_secret` unit tests plus a SQLite -> SQLite
integration test (CI-safe, no Postgres) proving FK-ordered copy, PK preservation, secret
re-encryption, and the safety abort / Postgres-only sequence-reset guard."""

from pathlib import Path

import pytest
from cryptography.fernet import Fernet, InvalidToken
from flask import Flask
from flask_migrate import upgrade

from jae import create_app
from jae.extensions import db
from jae.migrate_data import DestinationNotEmptyError, migrate_sqlite, reencrypt_secret


def _key() -> str:
    return Fernet.generate_key().decode()


# ---------------------------------------------------------------------------
# reencrypt_secret -- pure helper
# ---------------------------------------------------------------------------


def test_reencrypt_secret_roundtrips_under_the_new_key() -> None:
    key_a, key_b = _key(), _key()
    ciphertext_a = Fernet(key_a).encrypt(b"sk-ant-secret").decode()

    ciphertext_b = reencrypt_secret(ciphertext_a, key_a, key_b)

    assert ciphertext_b != ciphertext_a
    assert Fernet(key_b).decrypt(ciphertext_b.encode()).decode() == "sk-ant-secret"


def test_reencrypt_secret_wrong_source_key_fails() -> None:
    key_a, key_b, wrong_key = _key(), _key(), _key()
    ciphertext_a = Fernet(key_a).encrypt(b"sk-ant-secret").decode()

    with pytest.raises(InvalidToken):
        reencrypt_secret(ciphertext_a, wrong_key, key_b)


# ---------------------------------------------------------------------------
# migrate_sqlite -- SQLite -> SQLite integration
# ---------------------------------------------------------------------------


def _build_app(tmp_path: Path, db_name: str, encryption_key: str) -> Flask:
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / db_name}",
            "ENABLE_SCHEDULER": False,
            "ENCRYPTION_KEY": encryption_key,
        }
    )
    with app.app_context():
        upgrade()
    return app


def _seed_source(app: Flask) -> dict[str, str]:
    """One user with all three encrypted secrets (under this app's ENCRYPTION_KEY) plus
    favorite/job rows across FK boundaries. Returns the original plaintexts."""
    from jae.core import crypto
    from jae.core.models import (
        EmailIntakeSettings,
        FavoriteCompany,
        Job,
        NotificationChannel,
        User,
        UserSettings,
    )

    plaintexts = {
        "anthropic_api_key": "sk-ant-dev-key-123",
        "imap_password": "dev-imap-app-password",
        "slack_config": '{"webhook_url": "https://hooks.slack.test/dev"}',
    }
    with app.app_context():
        user = User(email="dev@example.com", password_hash="x", display_name="Dev")
        db.session.add(user)
        db.session.flush()

        db.session.add(
            UserSettings(
                user_id=user.id,
                anthropic_api_key_encrypted=crypto.encrypt(plaintexts["anthropic_api_key"]),
                anthropic_api_key_last4="-123",
            )
        )
        db.session.add(
            NotificationChannel(
                user_id=user.id,
                type="slack",
                config_encrypted=crypto.encrypt(plaintexts["slack_config"]),
                config_hint="...dev",
            )
        )
        db.session.add(
            EmailIntakeSettings(
                user_id=user.id,
                inbound_token="tok-dev",
                imap_username="jobs@example.com",
                imap_password_encrypted=crypto.encrypt(plaintexts["imap_password"]),
            )
        )
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        db.session.add(
            Job(
                id=101,
                user_id=user.id,
                dedup_hash="h-1",
                company="Acme",
                title="Sr Engineer",
                source_key="gh",
            )
        )
        db.session.add(
            Job(
                id=102,
                user_id=user.id,
                dedup_hash="h-2",
                company="Globex",
                title="Staff Eng",
                source_key="gh",
            )
        )
        db.session.commit()
    return plaintexts


def _table_counts(app: Flask) -> dict[str, int]:
    with app.app_context():
        return {
            table.name: db.session.execute(
                db.select(db.func.count()).select_from(table)
            ).scalar_one()
            for table in db.metadata.sorted_tables
            if table.name != "alembic_version"
        }


def test_migrate_sqlite_copies_all_tables_preserves_pks_and_reencrypts_secrets(
    tmp_path: Path,
) -> None:
    key_a, key_b = _key(), _key()
    source_app = _build_app(tmp_path, "source.sqlite3", key_a)
    plaintexts = _seed_source(source_app)
    source_path = str(tmp_path / "source.sqlite3")
    source_counts = _table_counts(source_app)
    assert source_counts["user"] == 1
    assert source_counts["job"] == 2
    assert source_counts["favorite_company"] == 1

    dest_app = _build_app(tmp_path, "dest.sqlite3", key_b)
    with dest_app.app_context():
        assert db.engine.dialect.name == "sqlite"
        result_counts = migrate_sqlite(source_path, source_encryption_key=key_a)

    assert result_counts == source_counts
    assert _table_counts(dest_app) == source_counts

    with dest_app.app_context():
        from jae.core import crypto
        from jae.core.models import EmailIntakeSettings, Job, NotificationChannel, UserSettings

        dest_settings = db.session.query(UserSettings).one()
        assert (
            crypto.decrypt(dest_settings.anthropic_api_key_encrypted)
            == plaintexts["anthropic_api_key"]
        )

        dest_channel = db.session.query(NotificationChannel).one()
        assert crypto.decrypt(dest_channel.config_encrypted) == plaintexts["slack_config"]

        dest_intake = db.session.query(EmailIntakeSettings).one()
        assert crypto.decrypt(dest_intake.imap_password_encrypted) == plaintexts["imap_password"]

        job_ids = sorted(j.id for j in db.session.query(Job).all())
        assert job_ids == [101, 102]


def test_migrate_sqlite_safety_abort_without_force(tmp_path: Path) -> None:
    key_a, key_b = _key(), _key()
    source_app = _build_app(tmp_path, "source2.sqlite3", key_a)
    _seed_source(source_app)
    source_path = str(tmp_path / "source2.sqlite3")

    dest_app = _build_app(tmp_path, "dest2.sqlite3", key_b)
    with dest_app.app_context():
        from jae.core.models import User

        db.session.add(User(email="already@example.com", password_hash="x", display_name="X"))
        db.session.commit()

        with pytest.raises(DestinationNotEmptyError):
            migrate_sqlite(source_path, source_encryption_key=key_a)


def test_migrate_sqlite_force_bypasses_the_abort(tmp_path: Path) -> None:
    """An empty source (nothing to insert) proves --force skips the abort check without
    risking a primary-key collision against the pre-seeded dest row."""
    key_a, key_b = _key(), _key()
    empty_source_app = _build_app(tmp_path, "empty_source.sqlite3", key_a)
    source_path = str(tmp_path / "empty_source.sqlite3")

    dest_app = _build_app(tmp_path, "dest3.sqlite3", key_b)
    with dest_app.app_context():
        from jae.core.models import User

        db.session.add(User(email="already@example.com", password_hash="x", display_name="X"))
        db.session.commit()

        counts = migrate_sqlite(source_path, source_encryption_key=key_a, force=True)

    assert counts["user"] == 0
    del empty_source_app
