"""Flask CLI commands — `seed`, `openapi-export` for the codegen pipeline, `run-scheduler`
(the dedicated single-process prod scheduler entrypoint), and `migrate-sqlite` (the one-time
dev SQLite -> prod Postgres data migration)."""

import json
import signal
import threading
from pathlib import Path
from types import FrameType

import click
from flask import Flask


def _install_shutdown_handler(stop_event: threading.Event) -> None:
    """SIGTERM (systemd stop) / SIGINT (Ctrl-C) -> shut the scheduler down cleanly and release
    the `stop_event.wait()` block in the run-scheduler command below."""
    from jae.scheduler import shutdown_scheduler

    def _handle(signum: int, frame: FrameType | None) -> None:
        shutdown_scheduler()
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)


def register_cli(app: Flask) -> None:
    @app.cli.command("seed")
    def seed() -> None:
        """Seed development data (harness only until Phase 1 adds the schema)."""
        click.echo("Nothing to seed yet - the schema arrives in Phase 1.")

    @app.cli.command("seed-sources")
    def seed_sources() -> None:
        """Seed the global JobSource catalog (idempotent; skips already-seeded keys)."""
        from jae.scraping.seed_sources import seed_global_sources

        count = seed_global_sources()
        click.echo(f"Inserted {count} global job sources.")

    @app.cli.command("openapi-export")
    @click.argument(
        "out", type=click.Path(dir_okay=False, path_type=Path), default=Path("openapi.json")
    )
    def openapi_export(out: Path) -> None:
        """Write the OpenAPI spec to OUT (default ./openapi.json)."""
        from jae.extensions import api

        out.write_text(json.dumps(api.spec.to_dict(), indent=2, sort_keys=True) + "\n")
        click.echo(f"Wrote {out}")

    @app.cli.command("run-scheduler")
    def run_scheduler() -> None:
        """Run the dedicated jae-scheduler process: starts the BackgroundScheduler with none of
        init_scheduler's dev-only guards, then blocks until SIGTERM/SIGINT stop it cleanly."""
        from jae.scheduler import start_scheduler

        start_scheduler(app)
        stop_event = threading.Event()
        _install_shutdown_handler(stop_event)
        click.echo("jae-scheduler running - waiting for SIGTERM/SIGINT")
        stop_event.wait()
        click.echo("jae-scheduler stopped")

    @app.cli.command("migrate-sqlite")
    @click.argument("sqlite_path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    @click.option(
        "--source-encryption-key",
        required=True,
        help="Fernet ENCRYPTION_KEY the source SQLite DB's secrets are encrypted under.",
    )
    @click.option(
        "--force",
        is_flag=True,
        default=False,
        help="Proceed even if the destination DB already has user rows.",
    )
    @click.option(
        "--batch",
        "batch_size",
        type=int,
        default=5000,
        show_default=True,
        help="Row-insert batch size per table.",
    )
    def migrate_sqlite_cmd(
        sqlite_path: Path, source_encryption_key: str, force: bool, batch_size: int
    ) -> None:
        """One-shot copy of every table from SQLITE_PATH into this app's configured DB (FK
        order, primary keys preserved), re-encrypting the 3 Fernet secret columns from
        --source-encryption-key to this app's ENCRYPTION_KEY, then resetting Postgres
        sequences (a no-op on SQLite). Assumes the dest schema already exists (`flask db
        upgrade`) and is empty."""
        from jae.migrate_data import migrate_sqlite

        counts = migrate_sqlite(
            str(sqlite_path),
            source_encryption_key=source_encryption_key,
            batch_size=batch_size,
            force=force,
        )
        for table_name, count in counts.items():
            click.echo(f"{table_name}: {count}")
        click.echo(f"Total: {sum(counts.values())}")
