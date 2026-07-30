"""Flask CLI commands — `seed`, `openapi-export` for the codegen pipeline, and `run-scheduler`,
the dedicated single-process prod scheduler entrypoint (the `jae-scheduler` systemd unit)."""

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
