# JAE Phase 0 — Foundation & Scaffolding: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An empty but fully styled JAE app that runs locally with one command — sidebar shell, dashboard landing, placeholder pages, a healthy Flask API, migrations that run, and green CI.

**Architecture:** Monorepo — Flask app-factory backend (`src/jae/`) with Flask-Smorest emitting an OpenAPI spec, and an Angular 22 SPA (`client/`) whose typed API client is generated from that spec (`ng-openapi-gen`). SQLite via SQLAlchemy 2.x + Alembic (Flask-Migrate), provider-agnostic for the later Postgres swap. Dark-first "Ink & Iris" design tokens drive Tailwind v4.

**Tech Stack:** Python 3.12+ / uv / Flask 3.1 / Flask-Smorest 0.47 / Flask-SQLAlchemy 3.1 / Flask-Migrate 4.1 / structlog 26 / pytest 9 / ruff / mypy · Angular 22 (standalone, signals, zoneless, Vitest) / pnpm / Tailwind 4.3 / ng-openapi-gen 1.0.5 · GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-07-15-phase0-foundation-design.md` (approved 2026-07-15).

## Global Constraints

- Repo root is `/Users/ecvil/Desktop/parental/jae` (git repo, remote `github.com/boomer199/jae`). All backend commands run from repo root via `uv run …`; all client commands run from `client/` via `pnpm …`.
- Python `>=3.12` (machine has 3.13.7). Never edit `requirements*.txt` (there are none) — deps live in `pyproject.toml`, managed by `uv add` / `uv sync`.
- **No SQLite-only SQL.** Everything through SQLAlchemy 2.x style (`Mapped` / `mapped_column`); raw SQL only where portable ANSI (health check's `SELECT 1` / `SELECT version_num FROM alembic_version`).
- **Design tokens (exact, from spec §3).** Tailwind theme names → hex: `bg #0E0F16`, `surface #171922`, `raised #1F2230`, `line #272B3B`, `ink #E8E9F2`, `muted #9095AC`, `accent #6E5DE7`, `accent-hover #8171F1`, `accent-text #A9A0FF`, `accent-soft #211E45`, `on-accent #FFFFFF`, `ok #55B87E`, `warn #D9A441`, `danger #DE6B5C`. Fonts: `font-serif` = Newsreader, `font-sans` = Inter, `font-mono` = JetBrains Mono (all self-hosted woff2, no CDN). Radii: `rounded-card` 12px, `rounded-control` 8px.
- **No pill shapes — ever.** `border-radius: 999px` / Tailwind `rounded-full` is banned on tags, badges, counts, buttons (they use `rounded-control`). Only true circles (status dots, avatars) may be round, and those live outside `client/src/app/ui/` (enforced by a test in Task 8).
- **No paid API calls anywhere in Phase 0.**
- Generated API client (`client/src/app/api/**`) and `openapi.json` are committed and never hand-edited; `make codegen` is the only writer.
- Flask dev server runs on **port 5001** (macOS AirPlay squats on 5000); the Angular proxy targets 5001.
- Every commit message ends with: `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>` (use a HEREDOC for multi-line `git commit -m`).
- **Commit approval (CLAUDE.md hard rule):** commits and pushes require the user's explicit approval. Approval to execute this plan covers exactly the `git commit` / `git push` steps written in it — anything beyond them needs fresh approval.
- If a command's real output differs from the plan's "Expected", stop and reconcile before continuing — don't force it green.

## File Map (what exists when Phase 0 is done)

```
jae/
  pyproject.toml, uv.lock          # Task 1
  Makefile                         # Task 1, extended in 5, 6, 11
  openapi.json                     # Task 11 (committed, generated)
  .github/workflows/ci.yml         # Task 12
  README.md                        # Task 12
  src/jae/
    __init__.py                    # create_app (Task 1; extended 2, 3, 4, 5)
    config.py                      # Task 1
    logging.py                     # Task 2
    extensions.py                  # Task 3 (db, migrate), Task 4 (api)
    cli.py                         # Task 5 (seed, openapi-export)
    api/__init__.py                # Task 4
    api/health.py                  # Task 4
    api/schemas/__init__.py        # Task 4
    api/schemas/health.py          # Task 4
    core/__init__.py               # Task 3
    core/models.py                 # Task 3 (AppMeta)
  migrations/                      # Task 3 (alembic, one migration)
  tests/
    conftest.py                    # Task 1, extended Task 3
    test_app.py                    # Task 1
    test_logging.py                # Task 2
    test_migrations.py             # Task 3
    test_health.py                 # Task 4
    test_cli.py                    # Task 5
  client/                          # Task 6 (ng new)
    proxy.conf.json                # Task 6
    ng-openapi-gen.json            # Task 11
    public/fonts/*.woff2           # Task 7
    src/styles.css                 # Task 7
    src/theme/tokens.css           # Task 7
    src/app/ui/{button,card,tag}/  # Task 8
    src/app/ui/{stat-tile,empty-state,skeleton}/   # Task 9
    src/app/ui/design-rules.spec.ts # Task 8
    src/app/shell/shell.component.ts, nav.ts        # Task 10
    src/app/shell/health-indicator.component.ts     # Task 11
    src/app/pages/{dashboard,placeholder-page}.component.ts  # Task 10
    src/app/api/**                 # Task 11 (generated)
```

---

### Task 1: Backend bootstrap — uv project, app factory, config, first test

**Files:**
- Create: `pyproject.toml`, `src/jae/__init__.py`, `src/jae/config.py`, `tests/conftest.py`, `tests/test_app.py`, `Makefile`

**Interfaces:**
- Produces: `jae.create_app(config_overrides: dict[str, Any] | None = None) -> Flask`; `jae.__version__: str = "0.1.0"`; `jae.config.load_config() -> dict[str, object]`; pytest fixtures `app` (Flask) and `client` (FlaskClient) in `tests/conftest.py`; Makefile targets `test`, `lint`, `dev-api`.

- [ ] **Step 1: Write `pyproject.toml`**

```toml
[project]
name = "jae"
version = "0.1.0"
description = "Job Application Engine — backend API"
requires-python = ">=3.12"
dependencies = [
    "flask>=3.1",
    "flask-smorest>=0.47",
    "flask-sqlalchemy>=3.1",
    "flask-migrate>=4.1",
    "sqlalchemy>=2.0",
    "structlog>=26.1",
]

[dependency-groups]
dev = [
    "pytest>=9.1",
    "ruff>=0.15",
    "mypy>=2.3",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/jae"]

[tool.pytest.ini_options]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.12"
strict = true
mypy_path = "src"
packages = ["jae"]

[[tool.mypy.overrides]]
module = ["flask_smorest.*", "flask_migrate.*", "flask_sqlalchemy.*"]
ignore_missing_imports = true

[[tool.mypy.overrides]]
module = ["jae.api.*"]
disallow_untyped_decorators = false
```

- [ ] **Step 2: Install deps**

Run: `uv sync`
Expected: creates `.venv/` and `uv.lock`; resolves flask 3.1.x, flask-smorest 0.47.x, pytest 9.x.

- [ ] **Step 3: Write the failing test**

`tests/test_app.py`:

```python
from jae import create_app


def test_app_factory_boots() -> None:
    app = create_app({"TESTING": True})
    assert app.testing
    assert app.config["API_TITLE"] == "JAE API"


def test_overrides_apply() -> None:
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://"})
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"
```

`tests/conftest.py`:

```python
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from jae import create_app


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    return create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite3'}",
        }
    )


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    return app.test_client()
```

- [ ] **Step 4: Run test to verify it fails**

Run: `uv run pytest -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'jae'` (or ImportError on `create_app`).

- [ ] **Step 5: Write minimal implementation**

`src/jae/config.py`:

```python
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def load_config() -> dict[str, object]:
    """Env-driven config; every value has a local-dev default."""
    return {
        "SQLALCHEMY_DATABASE_URI": os.environ.get(
            "DATABASE_URL", f"sqlite:///{_ROOT / 'instance' / 'jae.sqlite3'}"
        ),
        "SECRET_KEY": os.environ.get("SECRET_KEY", "dev-only-not-secret"),
        "LOG_LEVEL": os.environ.get("LOG_LEVEL", "INFO"),
        # required by flask-smorest
        "API_TITLE": "JAE API",
        "API_VERSION": "v1",
        "OPENAPI_VERSION": "3.0.3",
        "OPENAPI_URL_PREFIX": "/api",
    }
```

`src/jae/__init__.py`:

```python
from pathlib import Path
from typing import Any

from flask import Flask

from jae.config import load_config

__version__ = "0.1.0"


def create_app(config_overrides: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(load_config())
    if config_overrides:
        app.config.update(config_overrides)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    return app
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest -v`
Expected: 2 passed.

- [ ] **Step 7: Write the `Makefile` (initial targets)**

```make
.PHONY: test lint dev-api

test:
	uv run pytest

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy

dev-api:
	uv run flask --app jae:create_app run --debug --port 5001
```

- [ ] **Step 8: Lint clean**

Run: `uv run ruff format src tests && make lint`
Expected: ruff check passes, format check passes, mypy: no issues found.

- [ ] **Step 9: Commit**

```bash
git add pyproject.toml uv.lock src tests Makefile
git commit -m "$(cat <<'EOF'
feat: backend bootstrap - app factory, config, tooling

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 2: Structured logging (structlog) + request log

**Files:**
- Create: `src/jae/logging.py`, `tests/test_logging.py`
- Modify: `src/jae/__init__.py`

**Interfaces:**
- Consumes: `create_app`, fixtures from Task 1.
- Produces: `jae.logging.configure_logging(level: str) -> None`; every request logs a structlog event `"request"` with `method`, `path`, `status`.

- [ ] **Step 1: Write the failing test**

`tests/test_logging.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_logging.py -v`
Expected: FAIL — no `request` event captured (assertion error).

- [ ] **Step 3: Implement**

`src/jae/logging.py`:

```python
import logging
import sys

import structlog


def configure_logging(level: str) -> None:
    """Pretty console logs on a TTY (dev), JSON otherwise (prod/CI)."""
    logging.basicConfig(stream=sys.stdout, level=level.upper(), format="%(message)s")
    renderer: structlog.typing.Processor = (
        structlog.dev.ConsoleRenderer()
        if sys.stdout.isatty()
        else structlog.processors.JSONRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelNamesMapping()[level.upper()]
        ),
        cache_logger_on_first_use=True,
    )
```

In `src/jae/__init__.py`, add imports and wire the hook — the full file is now:

```python
from pathlib import Path
from typing import Any

import structlog
from flask import Flask, Response, request

from jae.config import load_config
from jae.logging import configure_logging

__version__ = "0.1.0"

_log = structlog.get_logger("jae.request")


def create_app(config_overrides: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(load_config())
    if config_overrides:
        app.config.update(config_overrides)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    configure_logging(str(app.config["LOG_LEVEL"]))

    @app.after_request
    def _log_request(response: Response) -> Response:
        _log.info(
            "request", method=request.method, path=request.path, status=response.status_code
        )
        return response

    return app
```

- [ ] **Step 4: Run all tests**

Run: `uv run pytest -v`
Expected: 3 passed.

- [ ] **Step 5: Lint + commit**

```bash
uv run ruff format src tests && make lint
git add src/jae/logging.py src/jae/__init__.py tests/test_logging.py
git commit -m "$(cat <<'EOF'
feat: structlog logging with per-request event

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: SQLAlchemy + Alembic + AppMeta migration round-trip

**Files:**
- Create: `src/jae/extensions.py`, `src/jae/core/__init__.py`, `src/jae/core/models.py`, `tests/test_migrations.py`, `migrations/` (generated by `flask db init`)
- Modify: `src/jae/__init__.py`, `tests/conftest.py`

**Interfaces:**
- Consumes: `create_app`.
- Produces: `jae.extensions.db` (Flask-SQLAlchemy, SQLAlchemy 2.x `DeclarativeBase`), `jae.extensions.migrate`, model `jae.core.models.AppMeta` (`id: int pk`, `key: str unique`, `value: str`); the `app` fixture now yields a migrated database.

- [ ] **Step 1: Write the failing test**

`tests/test_migrations.py`:

```python
from pathlib import Path

from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect

from jae import create_app


def _has_table(name: str) -> bool:
    from jae.extensions import db

    return inspect(db.engine).has_table(name)


def test_migration_round_trip(tmp_path: Path) -> None:
    app = create_app(
        {"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'mig.sqlite3'}"}
    )
    with app.app_context():
        upgrade()
        assert _has_table("app_meta")
        downgrade(revision="base")
        assert not _has_table("app_meta")
        upgrade()
        assert _has_table("app_meta")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_migrations.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'jae.extensions'`.

- [ ] **Step 3: Implement extensions and model**

`src/jae/extensions.py`:

```python
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
migrate = Migrate()
```

`src/jae/core/__init__.py` — empty file.

`src/jae/core/models.py`:

```python
from sqlalchemy.orm import Mapped, mapped_column

from jae.extensions import db


class AppMeta(db.Model):  # type: ignore[name-defined]
    """Key-value store proving the migration chain end to end."""

    __tablename__ = "app_meta"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    value: Mapped[str] = mapped_column(default="")
```

In `src/jae/__init__.py`, inside `create_app` after `configure_logging(...)`, add:

```python
    from jae.extensions import db, migrate

    db.init_app(app)
    migrate.init_app(app, db)
    from jae.core import models  # noqa: F401  (populate metadata for autogenerate)
```

- [ ] **Step 4: Initialize Alembic and generate the migration**

Run, from repo root:

```bash
uv run flask --app jae:create_app db init
uv run flask --app jae:create_app db migrate -m "create app_meta"
```

Expected: `migrations/` created; one file appears in `migrations/versions/` containing `op.create_table('app_meta', ...)` with `id`, `key`, `value` columns and a unique constraint on `key`. Open the file and confirm `downgrade()` drops the table.

- [ ] **Step 5: Update the `app` fixture to migrate**

`tests/conftest.py` — replace the `app` fixture with:

```python
@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite3'}",
        }
    )
    with app.app_context():
        upgrade()
    return app
```

and add `from flask_migrate import upgrade` to the imports.

- [ ] **Step 6: Run all tests**

Run: `uv run pytest -v`
Expected: 4 passed (round-trip test included).

- [ ] **Step 7: Lint + commit**

```bash
uv run ruff format src tests && make lint
git add src tests migrations
git commit -m "$(cat <<'EOF'
feat: SQLAlchemy + Alembic with app_meta migration round-trip

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 4: Flask-Smorest API + `/api/health`

**Files:**
- Create: `src/jae/api/__init__.py`, `src/jae/api/health.py`, `src/jae/api/schemas/__init__.py`, `src/jae/api/schemas/health.py`, `tests/test_health.py`
- Modify: `src/jae/extensions.py`, `src/jae/__init__.py`

**Interfaces:**
- Consumes: `db` from Task 3, `jae.__version__` from Task 1.
- Produces: `jae.extensions.api` (flask_smorest `Api`); `GET /api/health` → `{"version": str, "db_ok": bool, "migration_head": str | null}` with OpenAPI `operationId: getHealth`, tag `Health`; spec served at `/api/openapi.json`; `jae.api.register_blueprints(api: Api) -> None`.

- [ ] **Step 1: Write the failing tests**

`tests/test_health.py`:

```python
from flask.testing import FlaskClient


def test_health_ok(client: FlaskClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["version"] == "0.1.0"
    assert body["db_ok"] is True
    assert isinstance(body["migration_head"], str) and body["migration_head"]


def test_openapi_spec_served(client: FlaskClient) -> None:
    resp = client.get("/api/openapi.json")
    assert resp.status_code == 200
    spec = resp.get_json()
    assert "/api/health" in spec["paths"]
    assert spec["paths"]["/api/health"]["get"]["operationId"] == "getHealth"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_health.py -v`
Expected: FAIL — both 404 (no such routes).

- [ ] **Step 3: Implement**

Add to `src/jae/extensions.py` (import + singleton):

```python
from flask_smorest import Api
```

and after `migrate = Migrate()`:

```python
api = Api()
```

`src/jae/api/schemas/__init__.py` — empty file.

`src/jae/api/schemas/health.py`:

```python
from marshmallow import Schema, fields


class HealthSchema(Schema):
    version = fields.String(required=True)
    db_ok = fields.Boolean(required=True)
    migration_head = fields.String(required=True, allow_none=True)
```

`src/jae/api/health.py`:

```python
from typing import Any

from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import text

import jae
from jae.api.schemas.health import HealthSchema
from jae.extensions import db

blp = Blueprint("Health", __name__, url_prefix="/api/health", description="Service health")


@blp.route("")
class Health(MethodView):
    @blp.doc(operationId="getHealth")
    @blp.response(200, HealthSchema)
    def get(self) -> dict[str, Any]:
        db_ok = True
        migration_head: str | None = None
        try:
            with db.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                row = conn.execute(text("SELECT version_num FROM alembic_version")).first()
                migration_head = row[0] if row else None
        except Exception:
            db_ok = False
        return {"version": jae.__version__, "db_ok": db_ok, "migration_head": migration_head}
```

`src/jae/api/__init__.py`:

```python
from flask_smorest import Api

from jae.api.health import blp as health_blp


def register_blueprints(api: Api) -> None:
    api.register_blueprint(health_blp)
```

In `src/jae/__init__.py`, inside `create_app` right after the `models` import line, add:

```python
    from jae.api import register_blueprints
    from jae.extensions import api

    api.init_app(app)
    register_blueprints(api)
```

- [ ] **Step 4: Run all tests**

Run: `uv run pytest -v`
Expected: 6 passed.

- [ ] **Step 5: Lint + commit**

```bash
uv run ruff format src tests && make lint
git add src tests
git commit -m "$(cat <<'EOF'
feat: flask-smorest API with /api/health and OpenAPI spec

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 5: CLI — `flask seed` harness + `flask openapi-export`

**Files:**
- Create: `src/jae/cli.py`, `tests/test_cli.py`
- Modify: `src/jae/__init__.py`, `Makefile`

**Interfaces:**
- Consumes: `api` from Task 4.
- Produces: `flask seed` (no-op harness, Phase 1 fills it); `flask openapi-export [OUT]` writing a deterministic (sorted-keys) `openapi.json`; Makefile target `codegen` (backend half — extended in Task 11).

- [ ] **Step 1: Write the failing tests**

`tests/test_cli.py`:

```python
import json
from pathlib import Path

from flask import Flask


def test_seed_runs(app: Flask) -> None:
    result = app.test_cli_runner().invoke(args=["seed"])
    assert result.exit_code == 0, result.output
    assert "Phase 1" in result.output


def test_openapi_export_writes_spec(app: Flask, tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    result = app.test_cli_runner().invoke(args=["openapi-export", str(out)])
    assert result.exit_code == 0, result.output
    spec = json.loads(out.read_text())
    assert "/api/health" in spec["paths"]


def test_openapi_export_is_deterministic(app: Flask, tmp_path: Path) -> None:
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    app.test_cli_runner().invoke(args=["openapi-export", str(a)])
    app.test_cli_runner().invoke(args=["openapi-export", str(b)])
    assert a.read_text() == b.read_text()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_cli.py -v`
Expected: FAIL — exit code 2, "No such command 'seed'" (and 'openapi-export').

- [ ] **Step 3: Implement**

`src/jae/cli.py`:

```python
import json
from pathlib import Path

import click
from flask import Flask


def register_cli(app: Flask) -> None:
    @app.cli.command("seed")
    def seed() -> None:
        """Seed development data (harness only until Phase 1 adds the schema)."""
        click.echo("Nothing to seed yet - the schema arrives in Phase 1.")

    @app.cli.command("openapi-export")
    @click.argument(
        "out", type=click.Path(dir_okay=False, path_type=Path), default=Path("openapi.json")
    )
    def openapi_export(out: Path) -> None:
        """Write the OpenAPI spec to OUT (default ./openapi.json)."""
        from jae.extensions import api

        out.write_text(json.dumps(api.spec.to_dict(), indent=2, sort_keys=True) + "\n")
        click.echo(f"Wrote {out}")
```

In `src/jae/__init__.py`, inside `create_app` after `register_blueprints(api)`, add:

```python
    from jae.cli import register_cli

    register_cli(app)
```

- [ ] **Step 4: Run all tests**

Run: `uv run pytest -v`
Expected: 9 passed.

- [ ] **Step 5: Add the codegen Makefile target (backend half)**

Add to `Makefile` (`.PHONY` line becomes `.PHONY: test lint dev-api codegen`):

```make
codegen:
	uv run flask --app jae:create_app openapi-export openapi.json
```

Run: `make codegen`
Expected: `Wrote openapi.json` — do **not** commit `openapi.json` yet (Task 11 commits it together with the generated client). Run `rm openapi.json` after confirming.

- [ ] **Step 6: Lint + commit**

```bash
uv run ruff format src tests && make lint
git add src tests Makefile
git commit -m "$(cat <<'EOF'
feat: seed harness and deterministic openapi-export CLI

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 6: Angular 22 workspace — pnpm, ESLint, Tailwind v4, proxy

**Files:**
- Create: `client/` (via `ng new`), `client/proxy.conf.json`, `client/.postcssrc.json`
- Modify: `client/angular.json`, `client/src/styles.css`, `Makefile`

**Interfaces:**
- Produces: a building, testing Angular workspace at `client/` (standalone, signals, **zoneless**, Vitest); Tailwind v4 active; `pnpm start` serves on :4200 proxying `/api` → `http://127.0.0.1:5001`; Makefile targets `dev-client`, `dev`.

- [ ] **Step 1: Install pnpm (not on this machine yet)**

Run: `npm install -g pnpm && pnpm --version`
Expected: a 10.x version prints.

- [ ] **Step 2: Generate the workspace**

From repo root:

```bash
pnpm dlx @angular/cli@22 new client --directory client --style=css --ssr=false --zoneless --package-manager=pnpm --skip-git
```

Expected: `client/` scaffolded, deps installed with pnpm.
Fallback: if the CLI rejects `--zoneless`, re-run without it and answer the interactive prompt "zoneless application?" with **Yes**. All other prompts: defaults.

- [ ] **Step 3: Verify build + unit tests run (Vitest)**

Run, in `client/`: `pnpm exec ng build && pnpm exec ng test --watch=false`
Expected: build succeeds; the generated `app.spec.ts` passes under Vitest (Angular 22's default runner). If Karma appears instead, stop and switch the `test` builder to `@angular/build:unit-test` in `angular.json`.

- [ ] **Step 4: Add ESLint**

Run, in `client/`: `pnpm exec ng add @angular-eslint/schematics --skip-confirmation`
Then: `pnpm exec ng lint`
Expected: "All files pass linting."

- [ ] **Step 5: Add Tailwind v4**

Run, in `client/`: `pnpm add tailwindcss @tailwindcss/postcss postcss`

Create `client/.postcssrc.json`:

```json
{
  "plugins": {
    "@tailwindcss/postcss": {}
  }
}
```

Replace the content of `client/src/styles.css` with:

```css
@import "tailwindcss";
```

Run: `pnpm exec ng build`
Expected: build succeeds (Tailwind is now in the pipeline).

- [ ] **Step 6: Dev proxy**

Create `client/proxy.conf.json`:

```json
{
  "/api": {
    "target": "http://127.0.0.1:5001",
    "secure": false
  }
}
```

In `client/angular.json`, under `projects.client.architect.serve.options`, add (create `options` if absent):

```json
"options": {
  "proxyConfig": "proxy.conf.json"
}
```

- [ ] **Step 7: Extend the Makefile**

`.PHONY` line becomes `.PHONY: test lint dev-api dev-client dev codegen`. Add:

```make
dev-client:
	cd client && pnpm start

dev:
	$(MAKE) -j2 dev-api dev-client
```

Sanity check: run `make dev`, wait for both servers, then `curl -s http://localhost:4200/api/health` — expected: JSON with `"db_ok": true`. Stop with Ctrl-C.

- [ ] **Step 8: Commit**

```bash
git add client Makefile
git commit -m "$(cat <<'EOF'
feat: Angular 22 workspace - zoneless, Vitest, ESLint, Tailwind v4, dev proxy

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 7: Ink & Iris theme — self-hosted fonts + design tokens

**Files:**
- Create: `client/public/fonts/inter.woff2`, `client/public/fonts/newsreader.woff2`, `client/public/fonts/jetbrains-mono.woff2`, `client/src/theme/tokens.css`
- Modify: `client/src/styles.css`, `client/src/app/app.html`, `client/src/app/app.spec.ts`

**Interfaces:**
- Produces: Tailwind utilities for every token in Global Constraints (`bg-bg`, `bg-surface`, `bg-raised`, `border-line`, `text-ink`, `text-muted`, `bg-accent`, `text-accent-text`, `bg-accent-soft`, `text-on-accent`, `bg-ok`, `bg-warn`, `bg-danger`, `font-serif`, `font-sans`, `font-mono`, `rounded-card`, `rounded-control`); dark page ground applied on `body`; headings default to the serif.

- [ ] **Step 1: Download the font files (latin-subset variable woff2)**

From repo root:

```bash
mkdir -p client/public/fonts
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
curl -s -A "$UA" -o client/public/fonts/inter.woff2 "https://fonts.gstatic.com/s/inter/v20/UcC73FwrK3iLTeHuS_nVMrMxCp50SjIa1ZL7W0Q5nw.woff2"
curl -s -A "$UA" -o client/public/fonts/newsreader.woff2 "https://fonts.gstatic.com/s/newsreader/v26/cY9AfjOCX1hbuyalUrK4397yjIJFJpc.woff2"
curl -s -A "$UA" -o client/public/fonts/jetbrains-mono.woff2 "https://fonts.gstatic.com/s/jetbrainsmono/v24/tDbV2o-flEEny0FZhsfKu5WU4xD7OwGtT0rU.woff2"
ls -la client/public/fonts
```

Expected: three files, roughly 48K (inter), 132K (newsreader), 40K (jetbrains-mono). If a URL 404s (Google rotates version paths), fetch the current one: `curl -s -A "$UA" "https://fonts.googleapis.com/css2?family=<Family>:wght@<range>&display=swap"` and take the `latin` block's woff2 URL.

- [ ] **Step 2: Write `client/src/theme/tokens.css`**

```css
/* JAE design tokens — "Ink & Iris", dark-first.
   Source of truth: docs/superpowers/specs/2026-07-15-phase0-foundation-design.md §3.
   Rule: no pill shapes — border-radius 999px / rounded-full is banned on tags,
   badges, counts, and buttons. Only true circles (status dots, avatars) are round. */

@font-face {
  font-family: 'Inter';
  font-style: normal;
  font-weight: 100 900;
  font-display: swap;
  src: url('/fonts/inter.woff2') format('woff2-variations');
}
@font-face {
  font-family: 'Newsreader';
  font-style: normal;
  font-weight: 200 800;
  font-display: swap;
  src: url('/fonts/newsreader.woff2') format('woff2-variations');
}
@font-face {
  font-family: 'JetBrains Mono';
  font-style: normal;
  font-weight: 100 800;
  font-display: swap;
  src: url('/fonts/jetbrains-mono.woff2') format('woff2-variations');
}

@theme {
  --color-bg: #0E0F16;
  --color-surface: #171922;
  --color-raised: #1F2230;
  --color-line: #272B3B;
  --color-ink: #E8E9F2;
  --color-muted: #9095AC;
  --color-accent: #6E5DE7;
  --color-accent-hover: #8171F1;
  --color-accent-text: #A9A0FF;
  --color-accent-soft: #211E45;
  --color-on-accent: #FFFFFF;
  --color-ok: #55B87E;
  --color-warn: #D9A441;
  --color-danger: #DE6B5C;
  --font-serif: 'Newsreader', Georgia, serif;
  --font-sans: 'Inter', system-ui, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, monospace;
  --radius-card: 12px;
  --radius-control: 8px;
}
```

- [ ] **Step 3: Wire into `client/src/styles.css`**

```css
@import "tailwindcss";
@import "./theme/tokens.css";

body {
  background-color: var(--color-bg);
  color: var(--color-ink);
  font-family: var(--font-sans);
  -webkit-font-smoothing: antialiased;
}

h1, h2, h3, h4 {
  font-family: var(--font-serif);
  text-wrap: balance;
}
```

- [ ] **Step 4: Smoke-test via the root template**

Replace `client/src/app/app.html` with:

```html
<main class="min-h-dvh bg-bg text-ink p-8">
  <h1 class="font-serif text-3xl font-semibold">JAE</h1>
  <p class="mt-2 text-muted">Job Application Engine — shell arrives in Task 10.</p>
</main>
```

Replace the generated assertions in `client/src/app/app.spec.ts` so the render test matches:

```typescript
import { TestBed } from '@angular/core/testing';
import { App } from './app';

describe('App', () => {
  it('renders the wordmark', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('h1')?.textContent).toContain('JAE');
  });
});
```

(If the generated root component class/file names differ — e.g. `AppComponent` in `app.component.ts` — keep the generated names and adjust imports; do not rename files.)

- [ ] **Step 5: Verify**

Run, in `client/`: `pnpm exec ng test --watch=false && pnpm exec ng build`
Expected: tests pass, build succeeds. Optionally `make dev` and eyeball: dark page, serif "JAE" heading, Inter body text.

- [ ] **Step 6: Commit**

```bash
git add client/public/fonts client/src
git commit -m "$(cat <<'EOF'
feat: Ink & Iris tokens, self-hosted fonts, dark-first base styles

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 8: UI components I — Button, Card, Tag (+ the no-pill guard test)

**Files:**
- Create: `client/src/app/ui/button/button.component.ts`, `client/src/app/ui/button/button.component.spec.ts`, `client/src/app/ui/card/card.component.ts`, `client/src/app/ui/card/card.component.spec.ts`, `client/src/app/ui/tag/tag.component.ts`, `client/src/app/ui/tag/tag.component.spec.ts`, `client/src/app/ui/design-rules.spec.ts`

**Interfaces:**
- Consumes: Tailwind token utilities from Task 7.
- Produces: `ButtonComponent` (selector `button[jae-button]`, input `variant: 'primary' | 'ghost' | 'danger'` default `'primary'`); `CardComponent` (selector `jae-card`, content projection); `TagComponent` (selector `jae-tag`, input `tone: 'neutral' | 'accent'` default `'neutral'`). All standalone, OnPush, class-based styling only (no separate CSS files).

- [ ] **Step 1: Write the failing specs**

`client/src/app/ui/button/button.component.spec.ts`:

```typescript
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ButtonComponent } from './button.component';

@Component({
  imports: [ButtonComponent],
  template: `
    <button jae-button>Track</button>
    <button jae-button variant="ghost">Reject</button>
  `,
})
class HostComponent {}

describe('ButtonComponent', () => {
  async function render() {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    return fixture.nativeElement.querySelectorAll('button') as NodeListOf<HTMLButtonElement>;
  }

  it('defaults to the primary variant', async () => {
    const [primary] = await render();
    expect(primary.className).toContain('bg-accent');
    expect(primary.className).toContain('rounded-control');
    expect(primary.textContent).toContain('Track');
  });

  it('applies the ghost variant', async () => {
    const [, ghost] = await render();
    expect(ghost.className).toContain('border-line');
    expect(ghost.className).not.toContain('bg-accent ');
  });
});
```

`client/src/app/ui/card/card.component.spec.ts`:

```typescript
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { CardComponent } from './card.component';

@Component({
  imports: [CardComponent],
  template: `<jae-card><p>Body</p></jae-card>`,
})
class HostComponent {}

describe('CardComponent', () => {
  it('projects content inside a bordered surface', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const card: HTMLElement = fixture.nativeElement.querySelector('jae-card');
    expect(card.textContent).toContain('Body');
    expect(card.className).toContain('rounded-card');
    expect(card.className).toContain('bg-surface');
  });
});
```

`client/src/app/ui/tag/tag.component.spec.ts`:

```typescript
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { TagComponent } from './tag.component';

@Component({
  imports: [TagComponent],
  template: `
    <jae-tag>Workday</jae-tag>
    <jae-tag tone="accent">SWE Intern</jae-tag>
  `,
})
class HostComponent {}

describe('TagComponent', () => {
  it('renders neutral and accent tones, never pill-shaped', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const tags: NodeListOf<HTMLElement> = fixture.nativeElement.querySelectorAll('jae-tag');
    expect(tags[0].className).toContain('bg-raised');
    expect(tags[1].className).toContain('bg-accent-soft');
    for (const tag of tags) {
      expect(tag.className).toContain('rounded-control');
      expect(tag.className).not.toContain('rounded-full');
    }
  });
});
```

`client/src/app/ui/design-rules.spec.ts` — the repo-wide no-pill guard:

```typescript
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

describe('design rules', () => {
  it('no pill shapes in ui components (spec §3: rounded-full is banned)', () => {
    const files = walk(__dirname).filter((f) => f.endsWith('.ts') && !f.endsWith('.spec.ts'));
    expect(files.length).toBeGreaterThan(0);
    for (const file of files) {
      const source = readFileSync(file, 'utf8');
      expect(source, `${file} uses a banned pill radius`).not.toMatch(/rounded-full|999px/);
    }
  });
});
```

(If `__dirname` is undefined under the Vitest ESM setup, use `new URL('.', import.meta.url).pathname` instead.)

- [ ] **Step 2: Run specs to verify they fail**

Run, in `client/`: `pnpm exec ng test --watch=false`
Expected: FAIL — cannot resolve `./button.component` etc. (`design-rules` may already pass once any component file exists — that's fine).

- [ ] **Step 3: Implement the three components**

`client/src/app/ui/button/button.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export type ButtonVariant = 'primary' | 'ghost' | 'danger';

const BASE =
  'inline-flex items-center gap-2 rounded-control px-4 py-2 text-sm font-semibold ' +
  'transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-accent-text ' +
  'focus-visible:outline-offset-2 disabled:opacity-50 disabled:pointer-events-none';

const VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-on-accent hover:bg-accent-hover',
  ghost: 'bg-transparent text-muted border border-line hover:bg-raised',
  danger: 'bg-danger text-on-accent hover:opacity-90',
};

@Component({
  selector: 'button[jae-button]',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-content />`,
  host: { '[class]': 'classes()' },
})
export class ButtonComponent {
  readonly variant = input<ButtonVariant>('primary');
  protected readonly classes = computed(() => `${BASE} ${VARIANTS[this.variant()]}`);
}
```

`client/src/app/ui/card/card.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component } from '@angular/core';

@Component({
  selector: 'jae-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-content />`,
  host: { class: 'block rounded-card border border-line bg-surface' },
})
export class CardComponent {}
```

`client/src/app/ui/tag/tag.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export type TagTone = 'neutral' | 'accent';

const BASE = 'inline-flex items-center rounded-control px-2.5 py-0.5 text-xs font-medium';

const TONES: Record<TagTone, string> = {
  neutral: 'bg-raised text-muted border border-line',
  accent: 'bg-accent-soft text-accent-text',
};

@Component({
  selector: 'jae-tag',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-content />`,
  host: { '[class]': 'classes()' },
})
export class TagComponent {
  readonly tone = input<TagTone>('neutral');
  protected readonly classes = computed(() => `${BASE} ${TONES[this.tone()]}`);
}
```

- [ ] **Step 4: Run all client tests**

Run, in `client/`: `pnpm exec ng test --watch=false`
Expected: all specs pass, including `design rules`.

- [ ] **Step 5: Lint + commit**

```bash
cd client && pnpm exec ng lint && cd ..
git add client/src/app/ui
git commit -m "$(cat <<'EOF'
feat: Button, Card, Tag components + no-pill design-rule guard

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 9: UI components II — StatTile, EmptyState, Skeleton

**Files:**
- Create: `client/src/app/ui/stat-tile/stat-tile.component.ts` + `.spec.ts`, `client/src/app/ui/empty-state/empty-state.component.ts` + `.spec.ts`, `client/src/app/ui/skeleton/skeleton.component.ts` + `.spec.ts`

**Interfaces:**
- Consumes: token utilities (Task 7); guarded by `design-rules.spec.ts` (Task 8).
- Produces: `StatTileComponent` (selector `jae-stat-tile`, required inputs `value: string`, `label: string`); `EmptyStateComponent` (selector `jae-empty-state`, required inputs `title: string`, `message: string`, projected action slot); `SkeletonComponent` (selector `jae-skeleton`, inputs `width` default `'100%'`, `height` default `'1rem'`).

- [ ] **Step 1: Write the failing specs**

`client/src/app/ui/stat-tile/stat-tile.component.spec.ts`:

```typescript
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { StatTileComponent } from './stat-tile.component';

@Component({
  imports: [StatTileComponent],
  template: `<jae-stat-tile value="14" label="New today" />`,
})
class HostComponent {}

describe('StatTileComponent', () => {
  it('shows a mono value and a muted label', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.font-mono')?.textContent).toContain('14');
    expect(el.querySelector('.text-muted')?.textContent).toContain('New today');
  });
});
```

`client/src/app/ui/empty-state/empty-state.component.spec.ts`:

```typescript
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { EmptyStateComponent } from './empty-state.component';

@Component({
  imports: [EmptyStateComponent],
  template: `
    <jae-empty-state title="No jobs yet" message="Run a discovery to fill the inbox.">
      <button>Run discovery</button>
    </jae-empty-state>
  `,
})
class HostComponent {}

describe('EmptyStateComponent', () => {
  it('renders title, message and the projected action', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('h2')?.textContent).toContain('No jobs yet');
    expect(el.textContent).toContain('Run a discovery');
    expect(el.querySelector('button')?.textContent).toContain('Run discovery');
  });
});
```

`client/src/app/ui/skeleton/skeleton.component.spec.ts`:

```typescript
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { SkeletonComponent } from './skeleton.component';

@Component({
  imports: [SkeletonComponent],
  template: `<jae-skeleton width="8rem" height="2rem" />`,
})
class HostComponent {}

describe('SkeletonComponent', () => {
  it('applies the requested dimensions and pulse', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement.querySelector('jae-skeleton');
    expect(el.style.width).toBe('8rem');
    expect(el.style.height).toBe('2rem');
    expect(el.className).toContain('animate-pulse');
  });
});
```

- [ ] **Step 2: Run specs to verify they fail**

Run, in `client/`: `pnpm exec ng test --watch=false`
Expected: FAIL — cannot resolve the three new component files.

- [ ] **Step 3: Implement**

`client/src/app/ui/stat-tile/stat-tile.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-stat-tile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="font-mono text-2xl font-semibold tabular-nums">{{ value() }}</div>
    <div class="text-xs font-medium text-muted">{{ label() }}</div>
  `,
  host: { class: 'block min-w-28 rounded-card border border-line bg-surface px-4 py-3' },
})
export class StatTileComponent {
  readonly value = input.required<string>();
  readonly label = input.required<string>();
}
```

`client/src/app/ui/empty-state/empty-state.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-empty-state',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 class="font-serif text-xl font-semibold">{{ title() }}</h2>
    <p class="mt-1 max-w-prose text-sm text-muted">{{ message() }}</p>
    <div class="mt-4"><ng-content /></div>
  `,
  host: {
    class:
      'flex flex-col items-center justify-center rounded-card border border-dashed ' +
      'border-line px-8 py-16 text-center',
  },
})
export class EmptyStateComponent {
  readonly title = input.required<string>();
  readonly message = input.required<string>();
}
```

`client/src/app/ui/skeleton/skeleton.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-skeleton',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: ``,
  host: {
    class: 'block animate-pulse motion-reduce:animate-none rounded-control bg-raised',
    '[style.width]': 'width()',
    '[style.height]': 'height()',
  },
})
export class SkeletonComponent {
  readonly width = input('100%');
  readonly height = input('1rem');
}
```

- [ ] **Step 4: Run all client tests**

Run, in `client/`: `pnpm exec ng test --watch=false`
Expected: all pass (design-rules guard still green over the new files).

- [ ] **Step 5: Lint + commit**

```bash
cd client && pnpm exec ng lint && cd ..
git add client/src/app/ui
git commit -m "$(cat <<'EOF'
feat: StatTile, EmptyState, Skeleton components

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 10: Shell, routes, and placeholder pages

**Files:**
- Create: `client/src/app/shell/nav.ts`, `client/src/app/shell/shell.component.ts`, `client/src/app/shell/shell.component.spec.ts`, `client/src/app/pages/placeholder-page.component.ts`, `client/src/app/pages/dashboard.component.ts`, `client/src/app/app.routes.spec.ts`
- Modify: `client/src/app/app.routes.ts`, `client/src/app/app.config.ts`, `client/src/app/app.html`, `client/src/app/app.spec.ts`

**Interfaces:**
- Consumes: `EmptyStateComponent` (Task 9), token utilities (Task 7).
- Produces: `NAV_GROUPS: NavGroup[]` (`{ label: string; items: { label: string; path: string }[] }`); `ShellComponent` (selector `jae-shell` — rail + `<router-outlet />`); `PlaceholderPageComponent` with router-data-bound inputs `title: string`, `phase: string`, `description: string`; `DashboardComponent`; routes with `''` → `/dashboard` redirect and `withComponentInputBinding()` enabled. The shell's footer has an empty `<!-- health-indicator: Task 11 -->` slot.

- [ ] **Step 1: Write the failing routing spec**

`client/src/app/app.routes.spec.ts`:

```typescript
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { routes } from './app.routes';
import { NAV_GROUPS } from './shell/nav';

describe('app routes', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes, withComponentInputBinding()),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
  });

  it('redirects the empty path to /dashboard', async () => {
    const harness = await RouterTestingHarness.create('/');
    expect(harness.routeNativeElement?.textContent).toContain('Dashboard');
  });

  it('resolves every nav path to a page with a heading', async () => {
    const harness = await RouterTestingHarness.create();
    for (const item of NAV_GROUPS.flatMap((g) => g.items)) {
      await harness.navigateByUrl(item.path);
      const h1 = harness.routeNativeElement?.querySelector('h1');
      expect(h1?.textContent, `no h1 for ${item.path}`).toBeTruthy();
    }
  });
});
```

- [ ] **Step 2: Run spec to verify it fails**

Run, in `client/`: `pnpm exec ng test --watch=false`
Expected: FAIL — cannot resolve `./shell/nav`.

- [ ] **Step 3: Implement the nav model**

`client/src/app/shell/nav.ts`:

```typescript
export interface NavItem {
  label: string;
  path: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

/** Sidebar groups per the approved shell design (spec §7). */
export const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Find',
    items: [
      { label: 'Inbox', path: '/inbox' },
      { label: 'Sources', path: '/sources' },
    ],
  },
  {
    label: 'Track',
    items: [
      { label: 'Pipeline', path: '/pipeline' },
      { label: 'Follow-ups', path: '/follow-ups' },
    ],
  },
  {
    label: 'Prepare',
    items: [
      { label: 'Materials', path: '/materials' },
      { label: 'Network', path: '/network' },
    ],
  },
  {
    label: 'Learn',
    items: [{ label: 'Insights', path: '/insights' }],
  },
];
```

- [ ] **Step 4: Implement the pages**

`client/src/app/pages/placeholder-page.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';

/** Generic "coming in Phase N" page; title/phase/description arrive via route data. */
@Component({
  selector: 'jae-placeholder-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent],
  template: `
    <h1 class="font-serif text-3xl font-semibold">{{ title() }}</h1>
    <jae-empty-state
      class="mt-6 block"
      [title]="title() + ' arrives in ' + phase()"
      [message]="description()"
    />
  `,
})
export class PlaceholderPageComponent {
  readonly title = input.required<string>();
  readonly phase = input.required<string>();
  readonly description = input.required<string>();
}
```

`client/src/app/pages/dashboard.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';

@Component({
  selector: 'jae-dashboard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent],
  template: `
    <h1 class="font-serif text-3xl font-semibold">Dashboard</h1>
    <jae-empty-state
      class="mt-6 block"
      title="Your morning briefing lands here"
      message="Pipeline snapshot, follow-ups due, flagged emails, and new high-scoring
        jobs — populated as Phases 2 through 6 come online."
    />
  `,
})
export class DashboardComponent {}
```

- [ ] **Step 5: Implement the shell**

`client/src/app/shell/shell.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { NAV_GROUPS } from './nav';

@Component({
  selector: 'jae-shell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    <div class="flex min-h-dvh">
      <nav class="flex w-56 flex-none flex-col border-r border-line px-3 pb-4 pt-5">
        <a routerLink="/dashboard" class="px-2.5 pb-5 font-serif text-xl font-semibold">JAE</a>
        <a
          routerLink="/dashboard"
          routerLinkActive="bg-accent-soft text-accent-text font-semibold"
          class="rounded-control px-2.5 py-1.5 text-sm font-medium text-muted hover:bg-raised"
        >
          Dashboard
        </a>
        @for (group of groups; track group.label) {
          <p class="mb-1 mt-4 px-2.5 text-[10.5px] font-semibold uppercase tracking-widest text-muted/75">
            {{ group.label }}
          </p>
          @for (item of group.items; track item.path) {
            <a
              [routerLink]="item.path"
              routerLinkActive="bg-accent-soft text-accent-text font-semibold"
              class="rounded-control px-2.5 py-1.5 text-sm font-medium text-muted hover:bg-raised"
            >
              {{ item.label }}
            </a>
          }
        }
        <div class="flex-1"></div>
        <div class="flex flex-col gap-1.5 border-t border-line px-2.5 pt-3 text-xs text-muted">
          <!-- health-indicator: Task 11 -->
          <span>Next batch <span class="font-mono text-ink">—</span></span>
          <span>AI spend <span class="font-mono text-ink">$0.00</span> / mo</span>
          <a
            routerLink="/settings"
            routerLinkActive="text-accent-text"
            class="pt-1 font-medium hover:text-ink"
          >
            Settings
          </a>
        </div>
      </nav>
      <main class="min-w-0 flex-1 px-8 py-7">
        <router-outlet />
      </main>
    </div>
  `,
})
export class ShellComponent {
  protected readonly groups = NAV_GROUPS;
}
```

`client/src/app/shell/shell.component.spec.ts`:

```typescript
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ShellComponent } from './shell.component';
import { NAV_GROUPS } from './nav';

describe('ShellComponent', () => {
  it('renders every nav group and the status footer', async () => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(ShellComponent);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    for (const group of NAV_GROUPS) {
      expect(text).toContain(group.label);
      for (const item of group.items) expect(text).toContain(item.label);
    }
    expect(text).toContain('AI spend');
    expect(text).toContain('Settings');
  });
});
```

- [ ] **Step 6: Wire routes and the root component**

`client/src/app/app.routes.ts`:

```typescript
import { Routes } from '@angular/router';
import { DashboardComponent } from './pages/dashboard.component';
import { PlaceholderPageComponent } from './pages/placeholder-page.component';

const placeholder = (title: string, phase: string, description: string) => ({
  component: PlaceholderPageComponent,
  data: { title, phase, description },
});

export const routes: Routes = [
  { path: '', pathMatch: 'full' as const, redirectTo: 'dashboard' },
  { path: 'dashboard', component: DashboardComponent },
  {
    path: 'inbox',
    ...placeholder('Job Inbox', 'Phase 4', 'Keyboard-first triage of newly discovered jobs.'),
  },
  {
    path: 'sources',
    ...placeholder('Data Sources', 'Phase 2', 'Per-source health, yields, and run triggers.'),
  },
  {
    path: 'pipeline',
    ...placeholder('Pipeline', 'Phase 4', 'Kanban and list views of your applications.'),
  },
  {
    path: 'follow-ups',
    ...placeholder('Follow-ups', 'Phase 4', 'Rule-seeded and manual follow-ups, batch drafting.'),
  },
  {
    path: 'materials',
    ...placeholder('Materials', 'Phase 7', 'Tailored resumes, cover letters, and Q&A drafts.'),
  },
  {
    path: 'network',
    ...placeholder('Network', 'Phase 8', 'Your imported connections, matched to companies.'),
  },
  {
    path: 'insights',
    ...placeholder('Insights', 'Phase 9', 'Feedback themes, calibration, and funnel stats.'),
  },
  {
    path: 'settings',
    ...placeholder('Settings', 'Phase 1', 'API key, profile facts, writing samples, stages.'),
  },
  { path: '**', redirectTo: 'dashboard' },
];
```

In `client/src/app/app.config.ts`, ensure the router provider reads:

```typescript
provideRouter(routes, withComponentInputBinding()),
```

with `withComponentInputBinding` imported from `@angular/router`. Keep all other generated providers (zoneless change detection, error listeners) untouched.

Replace `client/src/app/app.html` with:

```html
<jae-shell />
```

Add `ShellComponent` to the root component's `imports` array (in the generated `app.ts` / `app.component.ts`):

```typescript
import { ShellComponent } from './shell/shell.component';
```

Update `client/src/app/app.spec.ts` — the root test now needs a router:

```typescript
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';

describe('App', () => {
  it('renders the shell wordmark', async () => {
    TestBed.configureTestingModule({ providers: [provideRouter(routes)] });
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JAE');
  });
});
```

(Again: if the generated root class is `AppComponent`, keep that name.)

- [ ] **Step 7: Run all client tests + build**

Run, in `client/`: `pnpm exec ng test --watch=false && pnpm exec ng build`
Expected: all pass; build succeeds. Then `make dev` and click through every nav item — each page shows its heading and empty state; unknown URLs land on Dashboard.

- [ ] **Step 8: Lint + commit**

```bash
cd client && pnpm exec ng lint && cd ..
git add client/src
git commit -m "$(cat <<'EOF'
feat: sidebar shell, routes, dashboard + placeholder pages

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 11: API client codegen + live health indicator

**Files:**
- Create: `client/ng-openapi-gen.json`, `client/src/app/api/**` (generated), `openapi.json` (generated, repo root), `client/src/app/shell/health-indicator.component.ts` + `.spec.ts`
- Modify: `Makefile`, `client/package.json` (devDep), `client/src/app/app.config.ts`, `client/src/app/shell/shell.component.ts`

**Interfaces:**
- Consumes: `flask openapi-export` (Task 5), shell footer slot (Task 10), `getHealth` operation (Task 4).
- Produces: generated `HealthService.getHealth(): Observable<Health>` and model `Health` (`{version: string; db_ok: boolean; migration_head: string | null}`) under `client/src/app/api/`; `HealthIndicatorComponent` (selector `jae-health-indicator`) rendered in the shell footer; full `make codegen` (export + generate, idempotent).

- [ ] **Step 1: Install the generator and configure it**

Run, in `client/`: `pnpm add -D ng-openapi-gen`

Create `client/ng-openapi-gen.json`:

```json
{
  "$schema": "./node_modules/ng-openapi-gen/ng-openapi-gen-schema.json",
  "input": "../openapi.json",
  "output": "src/app/api",
  "ignoreUnusedModels": false
}
```

- [ ] **Step 2: Complete the Makefile codegen target**

Replace the `codegen` target with:

```make
codegen:
	uv run flask --app jae:create_app openapi-export openapi.json
	cd client && pnpm exec ng-openapi-gen
```

- [ ] **Step 3: Generate and inspect**

Run: `make codegen`
Expected: `openapi.json` at repo root; `client/src/app/api/` contains a `services/health.service.ts` (class `HealthService`, method `getHealth`) and `models/health.ts` (fields `version`, `db_ok`, `migration_head`). If the generated file/class names differ, use the actual names in the imports below — do not edit generated files.

- [ ] **Step 4: Provide HttpClient**

In `client/src/app/app.config.ts`, add to `providers`:

```typescript
provideHttpClient(withFetch()),
```

importing both from `@angular/common/http`.

- [ ] **Step 5: Write the failing indicator spec**

`client/src/app/shell/health-indicator.component.spec.ts`:

```typescript
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { HealthIndicatorComponent } from './health-indicator.component';

describe('HealthIndicatorComponent', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('shows the API version when healthy', async () => {
    const fixture = TestBed.createComponent(HealthIndicatorComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/health')
      .flush({ version: '0.1.0', db_ok: true, migration_head: 'abc123' });
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('API 0.1.0');
  });

  it('shows a quiet offline state on error', async () => {
    const fixture = TestBed.createComponent(HealthIndicatorComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/health')
      .error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('API offline');
  });
});
```

- [ ] **Step 6: Run spec to verify it fails**

Run, in `client/`: `pnpm exec ng test --watch=false`
Expected: FAIL — cannot resolve `./health-indicator.component`.

- [ ] **Step 7: Implement the indicator**

`client/src/app/shell/health-indicator.component.ts`:

```typescript
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';
import { HealthService } from '../api/services/health.service';

/* The dot below is a true circle — allowed by the no-pill rule (spec §3),
   and it lives outside src/app/ui/ so the design-rules guard stays strict. */
@Component({
  selector: 'jae-health-indicator',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (health(); as h) {
      <span
        class="inline-block size-2 rounded-full"
        [class.bg-ok]="h.db_ok"
        [class.bg-warn]="!h.db_ok"
      ></span>
      <span>API <span class="font-mono text-ink">{{ h.version }}</span></span>
    } @else {
      <span class="inline-block size-2 rounded-full bg-danger"></span>
      <span>API offline</span>
    }
  `,
  host: { class: 'flex items-center gap-2' },
})
export class HealthIndicatorComponent {
  private readonly api = inject(HealthService);
  readonly health = toSignal(this.api.getHealth().pipe(catchError(() => of(null))), {
    initialValue: null,
  });
}
```

In `client/src/app/shell/shell.component.ts`: add `HealthIndicatorComponent` to the `imports` array, import it, and replace the `<!-- health-indicator: Task 11 -->` comment with:

```html
<jae-health-indicator />
```

- [ ] **Step 8: Run all client tests + build**

Run, in `client/`: `pnpm exec ng test --watch=false && pnpm exec ng build`
Expected: all pass (shell spec still green — it asserts on nav/footer text that hasn't changed), build succeeds.

- [ ] **Step 9: Verify codegen idempotency and the live loop**

Run `make codegen`, capture `git status --porcelain | sort` to a temp file, run `make codegen` again, and diff the two captures.
Expected: identical — the second regeneration is a byte-for-byte no-op on an unchanged spec.
Then `make dev`, open `http://localhost:4200` — the rail footer shows a green dot and "API 0.1.0". Stop the Flask process only; reload — "API offline" with a danger dot.

- [ ] **Step 10: Lint + commit**

```bash
cd client && pnpm exec ng lint && cd ..
git add openapi.json client Makefile
git commit -m "$(cat <<'EOF'
feat: generated API client + live health indicator in shell footer

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 12: CI workflow, README, push, and acceptance

**Files:**
- Create: `.github/workflows/ci.yml`, `README.md`

**Interfaces:**
- Consumes: everything.
- Produces: green CI on `main`; a README quickstart.

- [ ] **Step 1: Write `.github/workflows/ci.yml`**

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:

jobs:
  backend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --locked
      - run: uv run ruff check src tests
      - run: uv run ruff format --check src tests
      - run: uv run mypy
      - run: uv run pytest

  frontend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: client
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
        with:
          version: 10
      - uses: actions/setup-node@v4
        with:
          node-version: 24
          cache: pnpm
          cache-dependency-path: client/pnpm-lock.yaml
      - run: pnpm install --frozen-lockfile
      - run: pnpm exec ng lint
      - run: pnpm exec ng test --watch=false
      - run: pnpm exec ng build

  contract:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - uses: pnpm/action-setup@v4
        with:
          version: 10
      - uses: actions/setup-node@v4
        with:
          node-version: 24
          cache: pnpm
          cache-dependency-path: client/pnpm-lock.yaml
      - run: uv sync --locked
      - run: uv run flask --app jae:create_app openapi-export openapi.json
      - run: cd client && pnpm install --frozen-lockfile && pnpm exec ng-openapi-gen
      - run: git diff --exit-code
```

- [ ] **Step 2: Write `README.md`**

```markdown
# JAE — Job Application Engine

A personal, multi-user job-search copilot. Flask + SQLAlchemy backend, Angular 22
frontend, OpenAPI-generated client, dark-first "Ink & Iris" design system.

**Docs:** `JAE_BUILD_PLAN.md` (master spec) ·
`docs/superpowers/specs/` (approved designs) · `CLAUDE.md` (working agreements).

## Quickstart

    uv sync                 # backend deps
    cd client && pnpm install && cd ..
    make dev                # Flask :5001 + Angular :4200

Open http://localhost:4200 — you land on the Dashboard.

## Development

    make test               # backend pytest
    make lint               # ruff + mypy
    make codegen            # openapi.json -> client/src/app/api (committed)
    cd client && pnpm exec ng test --watch=false   # frontend tests

Phase 0 delivers the styled shell and plumbing; features arrive phase-by-phase
(see `JAE_BUILD_PLAN.md` §13).
```

- [ ] **Step 3: Commit and push**

```bash
git add .github README.md
git commit -m "$(cat <<'EOF'
ci: backend, frontend, and contract-drift jobs; README quickstart

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>
EOF
)"
git push
```

- [ ] **Step 4: Watch CI to green**

Run: `gh run watch --exit-status` (or `gh run list --limit 1` then `gh run watch <id> --exit-status`)
Expected: all three jobs pass. If a job fails: `gh run view --log-failed`, fix the root cause locally, run the equivalent local command to confirm, commit (message prefix `fix:`), push, and watch again. Do not disable or skip checks to get green.

- [ ] **Step 5: Acceptance walkthrough (spec §10)**

Verify each criterion and record the result:

1. `make dev` → both servers; `http://localhost:4200` redirects to `/dashboard`. Expected: yes.
2. Sidebar shows Find/Track/Prepare/Learn + footer; every item routes to a styled page. Expected: yes.
3. Rail footer shows live API version + green DB dot. Expected: yes.
4. `make test` green; `make lint` clean; client tests green. Expected: yes.
5. Fresh-file migration round-trip (covered by `tests/test_migrations.py`). Expected: pass.
6. `make codegen` idempotent (second run leaves a clean tree). Expected: yes.
7. CI green on GitHub. Expected: yes (Step 4).
8. No paid API calls anywhere. Expected: `grep -ri anthropic src client/src --include='*.py' --include='*.ts'` returns nothing.

---

## Verification against spec §10 (traceability)

| Spec acceptance criterion | Covered by |
|---|---|
| 1. `make dev` + redirect to /dashboard | Tasks 6, 10; walkthrough 12.5 |
| 2. Sidebar groups + placeholder routes | Task 10 |
| 3. Live health in rail footer | Tasks 4, 11 |
| 4. Tests + lint green both sides | every task's test/lint steps |
| 5. Migration round-trip | Task 3 |
| 6. Codegen idempotent | Tasks 5, 11 (Step 9) |
| 7. CI green | Task 12 |
| 8. No paid calls | Constraint + walkthrough 12.5(8) |

Spec §4–§9 requirements map: repo/tooling → Tasks 1, 6; backend skeleton → Tasks 1–5;
contract pipeline → Tasks 5, 11; shell & design system → Tasks 7–10; CI → Task 12;
Phase 0 testing scope → per-task specs.



