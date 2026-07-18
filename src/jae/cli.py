"""Flask CLI commands — `flask seed` and `flask openapi-export` for the codegen pipeline."""

import json
from pathlib import Path

import click
from flask import Flask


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
