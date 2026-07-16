# Phase 0 — Foundation & Scaffolding: Design

**Date:** 2026-07-15
**Status:** Approved (design presented and approved in session; this document is the written record)
**Parent spec:** `JAE_BUILD_PLAN.md` §13 Phase 0 (plus §3 stack, §6 design system)

---

## 1. Context & goal

JAE (Job Application Engine) is a ground-up rebuild of an agentic job-search system per
`JAE_BUILD_PLAN.md`. Nothing is built yet. Phase 0 lays the foundation every later phase
stands on: repo, tooling, backend skeleton, frontend shell, design system, CI.

**Deliverable:** an empty but fully styled app that runs locally with one command — sidebar
shell, dashboard landing, placeholder pages for every planned screen, a healthy Flask API
behind it, migrations that run, CI that is green.

## 2. Decisions locked in this design round

These were settled interactively on 2026-07-15 (visual rounds via the design-comparison
artifact) and supersede the corresponding open items in `JAE_BUILD_PLAN.md` §14:

| Decision | Outcome |
|---|---|
| Project name (§14-1) | **JAE** — repo `jae`, Python package `jae`, UI wordmark "JAE" |
| Frontend (§14-5b) | **Angular SPA** (latest stable, standalone components, signals, zoneless) |
| Auth scope (§14-5) | **Full Flask-JWT auth from Phase 1** (Phase 0 ships no auth; routes are structured so guards/interceptor slot in without rework) |
| Type system (§14-8) | **Newsreader** (headings) + **Inter** (body/UI) + **JetBrains Mono** (numeric/data), self-hosted woff2 |
| Visual direction (§14-8) | **"Ink & Iris", dark-first** — blue-black surfaces, violet accent. Replaces the §6.1 cream/terracotta palette. |
| App shell | **Grouped sidebar** (Find / Track / Prepare / Learn) with a status footer (next batch · AI spend · Settings) |
| Landing after sign-in | **Dashboard** (morning-briefing home; Inbox one click away) |
| API contract | **OpenAPI + codegen** — Flask-Smorest emits the spec; typed Angular client is generated, drift fails CI |
| Git hosting | **Private GitHub repo** (`gh`-created), GitHub Actions CI from day one |

## 3. Design tokens (v1 — "Ink & Iris")

Defined as CSS custom properties in one file (`client/src/theme/tokens.css`); Tailwind v4
consumes them. Dark is the primary, designed theme; a light theme can be derived later from
the same token names.

```
Color
  --bg            #0E0F16   (blue-black page ground)
  --surface       #171922   (cards, rail)
  --surface-alt   #1F2230   (hover fills, pills)
  --border        #272B3B
  --text          #E8E9F2
  --muted         #9095AC
  --accent        #6E5DE7   (iris violet — primary buttons, active nav underline)
  --accent-hover  #8171F1
  --accent-text   #A9A0FF   (links, active nav text, badge text on dark)
  --accent-soft   #211E45   (badge/pill fills, active nav fill)
  --on-accent     #FFFFFF   (text on accent fills)
  --success       #55B87E
  --warning       #D9A441
  --danger        #DE6B5C

Type
  Headings/wordmark: Newsreader (variable, opsz), weight ~600–650
  Body/UI:           Inter (variable), 400/500/600
  Numeric/data:      JetBrains Mono, tabular-nums (scores, counts, money, times)

Shape & space
  --radius: 12px cards · 8px controls
  Spacing scale: 4 / 8 / 12 / 16 / 24 / 32 / 48
  Motion: 150–200ms ease; prefers-reduced-motion respected
```

**No pill shapes — ever.** Fully-rounded capsule corners (`border-radius: 999px`) are never
used: tags, badges, counts, and buttons all take the 8px control radius. (Circular elements
that aren't capsules — avatars, status dots — are unaffected.)

Fonts are self-hosted woff2 in the repo (no CDN at runtime). Latin subsets suffice initially.

Contrast notes verified during selection: text/muted on `--bg` and `--surface` pass WCAG AA;
white on `--accent` passes for button-size text.

## 4. Repo & tooling

- Monorepo per plan §3.2: `src/jae/` (Flask), `client/` (Angular), `migrations/`, `tests/`, `docs/`.
- **Python 3.12+**, deps via **uv** (`pyproject.toml`, `uv.lock`).
- Lint/format **ruff**, types **mypy**, tests **pytest**.
- **Angular** latest stable via `ng new` (standalone, signals, zoneless change detection),
  package manager **pnpm**, **Tailwind v4** (CSS-first config on top of tokens.css),
  **ESLint**, **Vitest**.
- Root **Makefile**: `make dev` (Flask :5000 + Angular :4200 with `/api` proxy),
  `make test`, `make lint`, `make codegen`, `make migrate`, `make seed`.
- `.gitignore` covers Python, Node, SQLite files, `.env`, editor cruft.

## 5. Backend skeleton

```
src/jae/
  __init__.py      # create_app() app factory
  config.py        # env-driven: DATABASE_URL (sqlite:///... default), SECRET_KEY, LOG_LEVEL
  extensions.py    # db (SQLAlchemy 2.x), migrate (Alembic via Flask-Migrate), smorest Api
  logging.py       # structlog configuration (JSON in prod, pretty in dev)
  cli.py           # `flask seed` harness (no-op body until Phase 1)
  api/
    __init__.py    # blueprint registration
    health.py      # GET /api/health
    schemas/
      health.py    # marshmallow schema for the health payload
  core/
    __init__.py
    models.py      # AppMeta only (id, key, value) — proves the migration chain
```

- **Flask-Smorest** wraps every blueprint; endpoint schemas auto-emit the OpenAPI document
  (`/api/openapi.json` in dev; exported to a file for codegen).
- **`GET /api/health`** returns `{version, db_ok, migration_head}` — exercises config, db,
  Alembic, schema serialization, and gives the frontend rail footer something real to show.
- Error envelope: Flask-Smorest's default JSON error shape (`code`, `status`, `message`).
  All requests logged via structlog.
- Alembic initialized with one migration creating `app_meta`; upgrade → downgrade → upgrade
  must run clean. The real schema (plan §5) lands in Phase 1 as new migrations.
- Design rule honored: no SQLite-only SQL; everything through SQLAlchemy so the Phase 11
  Postgres swap is a URL change.

## 6. API contract pipeline

```
Flask-Smorest ──> openapi.json ──> ng-openapi-gen ──> client/src/app/api/ (models + services)
```

- `make codegen` exports the spec (app context, no server needed) and regenerates the client.
- Generated code **is committed**; CI re-runs codegen and fails on `git diff` — the contract
  cannot silently drift.
- `ng-openapi-gen` produces idiomatic Angular `HttpClient` services (works with the Phase 1
  JWT interceptor); pure npm dependency, no Java.

## 7. Frontend shell & design system

```
client/src/app/
  app.config.ts / app.routes.ts   # zoneless, router, default route → /dashboard
  shell/                          # sidebar rail, status footer, page container
  pages/                          # dashboard, inbox, sources, pipeline, followups,
                                  #   materials, network, insights, settings
  ui/                             # button, card, pill, stat-tile, empty-state, skeleton
  api/                            # generated (do not edit)
  ../theme/tokens.css, fonts/
```

- **Shell:** the approved sidebar — wordmark; groups **Find** (Inbox, Sources), **Track**
  (Pipeline, Follow-ups), **Prepare** (Materials, Network), **Learn** (Insights); footer with
  next-batch time (placeholder "—" until Phase 5), month AI spend (placeholder "$0.00" until
  Phase 3), and Settings. Active item: `--accent-soft` fill + `--accent-text`.
- **Routes:** every planned screen exists as a styled placeholder page (EmptyState: which
  phase delivers it). Dashboard is the default route and states what it will become.
- The rail footer's health indicator calls `GET /api/health` through the generated client —
  the one live end-to-end path in Phase 0. If the API is unreachable, the indicator shows a
  quiet offline state (no toasts, no alarm).
- **Base components (YAGNI-scoped):** Button (primary/ghost/danger), Card, Tag
  (rounded-rectangle — never pill-shaped), StatTile, EmptyState, Skeleton. Modal/toast/sliders/diff-viewer etc. are built with the screens that
  need them.
- Accessibility baseline from day one: visible focus states, keyboard-reachable nav,
  reduced-motion respected, AA contrast (already checked for the tokens).

## 8. CI (GitHub Actions)

One workflow, three jobs, on push + PR to `main`:

1. **backend** — uv sync; ruff check + format check; mypy; pytest.
2. **frontend** — pnpm install; eslint; vitest; production build.
3. **contract** — export openapi.json + run codegen; fail if working tree differs.

No deploy jobs until Phase 11.

## 9. Testing (Phase 0 scope)

- **pytest:** app factory boots; `/api/health` returns 200 with expected shape; Alembic
  upgrade/downgrade round-trip on a temp SQLite file.
- **Vitest:** shell renders all nav groups; router resolves each placeholder route;
  health-indicator component renders both ok and offline states.
- Depth arrives with features (plan §11); Phase 0 only proves the plumbing.

## 10. Acceptance criteria

1. `make dev` starts both servers; `http://localhost:4200` redirects to `/dashboard`.
2. Sidebar shows all four groups + footer; every nav item routes to a styled placeholder.
3. Rail footer health indicator shows live API version + DB status.
4. `make test` green on both sides; `make lint` clean.
5. Alembic upgrade/downgrade/upgrade runs clean against a fresh SQLite file.
6. `make codegen` is idempotent on an unchanged spec.
7. CI green on GitHub on the scaffold commit.
8. Nothing in Phase 0 makes a paid API call.

## 11. Out of scope for Phase 0

Auth & first-run wizard (Phase 1), full schema (Phase 1), scrapers/discovery (Phase 2),
scoring (Phase 3), triage/pipeline interactions (Phase 4), notifications/scheduler (Phase 5),
email intake (Phase 6), materials (Phase 7), networking (Phase 8), learning loop (Phase 9),
interview prep (Phase 10), deploy (Phase 11). No light theme yet (tokens are structured so
one can be added without component changes).

## 12. Risks & notes

- **Zoneless Angular** is stable but newer than zone-based; if a third-party component
  misbehaves, re-enabling zones is a config change, not a rewrite.
- **ng-openapi-gen** version is pinned; if it stalls as a project, `openapi-generator-cli`
  (Java) or `@hey-api/openapi-ts` are drop-in alternatives behind the same `make codegen`.
- **Font subsets:** latin-only initially; extend subsets if non-latin content appears.
- The §6.1 palette in `JAE_BUILD_PLAN.md` is superseded by §3 above; the build plan carries
  a pointer note so the master spec stays truthful.
