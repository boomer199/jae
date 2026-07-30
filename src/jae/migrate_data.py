"""One-shot SQLite -> Postgres data migration for the AWS deploy: FK-ordered batched table
copy preserving primary keys, Fernet secret re-encryption (dev key -> prod key), and a
Postgres sequence reset. Backs the `flask migrate-sqlite` CLI command (see `cli.py`)."""

from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from flask import current_app
from sqlalchemy import create_engine, select, text

from jae.extensions import db

# (table, column) pairs holding a Fernet-encrypted secret that must be decrypted under the
# source key and re-encrypted under the destination app's ENCRYPTION_KEY as rows are copied.
_ENCRYPTED_COLUMNS = {
    ("user_settings", "anthropic_api_key_encrypted"),
    ("email_intake_settings", "imap_password_encrypted"),
    ("notification_channel", "config_encrypted"),
}


def reencrypt_secret(value: str, src_key: str, dst_key: str) -> str:
    """Pure: decrypt VALUE (a Fernet token) under SRC_KEY, re-encrypt the plaintext under
    DST_KEY. No app context needed -- both keys are passed in explicitly."""
    plaintext = Fernet(src_key).decrypt(value.encode())
    return Fernet(dst_key).encrypt(plaintext).decode()


class DestinationNotEmptyError(RuntimeError):
    """Raised when the destination DB already has `user` rows and `--force` wasn't given."""


def migrate_sqlite(
    sqlite_path: str,
    *,
    source_encryption_key: str,
    batch_size: int = 5000,
    force: bool = False,
) -> dict[str, int]:
    """Copy every table from the source SQLite DB at `sqlite_path` into the current app's
    configured (destination) DB, in FK-dependency order, preserving primary keys, batched by
    `batch_size`. The three Fernet-encrypted secret columns are decrypted under
    `source_encryption_key` and re-encrypted under the destination app's ENCRYPTION_KEY.
    Aborts (raises DestinationNotEmptyError) if the destination `user` table already has rows,
    unless `force` is set. Returns a per-table copied-row-count dict. Must run inside an app
    context (the destination DB is `db.engine`, i.e. Postgres in prod)."""
    dest_key = str(current_app.config["ENCRYPTION_KEY"])
    source_engine = create_engine(f"sqlite:///{Path(sqlite_path).resolve()}")
    try:
        user_table = db.metadata.tables["user"]
        counts: dict[str, int] = {}
        with source_engine.connect() as source_conn, db.engine.begin() as dest_conn:
            already_seeded = dest_conn.execute(select(user_table.c.id).limit(1)).first()
            if already_seeded is not None and not force:
                raise DestinationNotEmptyError(
                    "Destination DB already has user rows -- refusing to migrate without "
                    "--force (this would duplicate or clobber existing data)."
                )

            for table in db.metadata.sorted_tables:
                if table.name == "alembic_version":
                    continue
                # Stream the source table with a buffered/server-side cursor (yield_per) instead
                # of materializing every row up front -- for ~83k `job` rows with Text/JSON
                # columns, loading the whole table would blow past the box's 2GB. Peak memory is
                # one batch, not the whole table; each batch is re-encrypted and inserted as it
                # fills.
                result = source_conn.execute(select(table).execution_options(yield_per=batch_size))
                count = 0
                chunk: list[dict[str, Any]] = []
                for row in result.mappings():
                    record = dict(row)
                    for col_table, col_name in _ENCRYPTED_COLUMNS:
                        if table.name == col_table and record.get(col_name):
                            record[col_name] = reencrypt_secret(
                                record[col_name], source_encryption_key, dest_key
                            )
                    chunk.append(record)
                    if len(chunk) >= batch_size:
                        dest_conn.execute(table.insert(), chunk)
                        count += len(chunk)
                        chunk = []
                if chunk:
                    dest_conn.execute(table.insert(), chunk)
                    count += len(chunk)
                counts[table.name] = count

            # Postgres AUTOINCREMENT is a sequence that only advances on INSERT ... DEFAULT --
            # the batched inserts above set `id` explicitly, so it never moved. Reset it to
            # max(id) so the next unqualified insert doesn't collide with a copied row. SQLite
            # needs no equivalent step: its AUTOINCREMENT continues from max(id) automatically.
            if db.engine.dialect.name == "postgresql":
                for table in db.metadata.sorted_tables:
                    if table.name == "alembic_version" or "id" not in table.columns:
                        continue
                    dest_conn.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence(:t, 'id'), "
                            f'COALESCE((SELECT max(id) FROM "{table.name}"), 1))'
                        ),
                        {"t": table.name},
                    )
        return counts
    finally:
        source_engine.dispose()
