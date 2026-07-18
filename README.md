# JAE — Job Application Engine

A personal, multi-user job-search copilot. Flask + SQLAlchemy backend, Angular 22
frontend, OpenAPI-generated client, dark-first "Ink & Iris" design system.

**Docs:** `JAE_BUILD_PLAN.md` (master spec) ·
`docs/superpowers/specs/` (approved designs) · `CLAUDE.md` (working agreements).

## Quickstart

    uv sync                                            # backend deps
    cd client && pnpm install && cd ..
    uv run flask --app jae:create_app db upgrade       # create/upgrade local SQLite DB
    uv run flask --app jae:create_app seed-sources     # seed the global discovery catalog
    make dev                                           # Flask :5001 + Angular :4200

Open http://localhost:4200 — you land on the Dashboard.

## Development

    make test               # backend pytest
    make lint               # ruff + mypy
    make codegen            # openapi.json -> client/src/app/api (generated, gitignored)
    cd client && pnpm exec ng test --watch=false   # frontend tests

Phase 0 delivers the styled shell and plumbing; features arrive phase-by-phase
(see `JAE_BUILD_PLAN.md` §13).
