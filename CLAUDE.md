# CLAUDE.md — JAE (Job Application Engine)

## Hard rules (read first)

1. **Never commit without explicit approval.** Do not run `git commit` or `git push` unless
   Everett has explicitly approved it in the current conversation. Stage nothing silently;
   prepare changes and present a summary instead. Approval to execute a written plan counts
   as approval for the commit steps that plan spells out — nothing beyond them.
2. **Never spend money without a cost-estimated confirmation.** Every paid API call
   (Anthropic, anything metered) is gated behind an explicit per-call confirm. Phase 0–2
   code must make zero paid calls.
3. **Human-in-the-loop.** JAE prepares, drafts, and suggests; it never sends a message,
   submits an application, or contacts anyone autonomously. The same applies to you as a
   session: no outward-facing actions without approval.
4. **UX-first.** Before implementing any screen or flow, run the §12 UX-question protocol
   from `JAE_BUILD_PLAN.md` (entry, primary action, layout options, empty/loading/error
   states, next action, input model, reversibility, cost).

## What this is

A multi-user job-search copilot: discovers jobs across ATSes (Workday CxS is the crown
jewel), scores them in two stages (free deterministic pass → cost-gated AI pass), tracks
applications through a tags-not-stages pipeline, drafts materials grounded in the user's
real writing, watches favorites, reads a dedicated inbox, and learns from outcomes.

## Key documents

- `JAE_BUILD_PLAN.md` — master spec. §13 roadmap (Phases 0–11), §12 UX protocol, §14 decisions.

## Stack

- **Backend:** Python 3.12+, Flask 3 app factory (`src/jae/`), Flask-Smorest (OpenAPI),
  SQLAlchemy 2.x + Alembic via Flask-Migrate, SQLite now / Postgres later (no
  SQLite-only SQL — keep the schema portable), structlog. Deps managed by **uv** only.
- **Frontend:** Angular 22 (`client/`) — standalone components, signals, zoneless, Vitest,
  ESLint, Tailwind v4, **pnpm** only.
- **Contract:** `make codegen` → `flask openapi-export` writes `openapi.json` →
  `ng-openapi-gen` writes `client/src/app/api/`. Both are **generated and gitignored** —
  never hand-edit; `make build` / `make dev-client` regenerate automatically, and CI
  runs `make codegen` before building the frontend.

## Run

- `make dev` — Flask API on **:5001** + Angular on :4200 (proxy `/api` → 5001).
  Port 5001 because macOS AirPlay squats on 5000.
- `make dev-api` / `make dev-client` — each side alone.

## Test & lint

- Backend: `make test` (pytest) · `make lint` (ruff check, ruff format --check, mypy).
- Frontend: `cd client && pnpm exec ng test --watch=false` · `pnpm exec ng lint`.
- Contract: `make codegen` regenerates the client at any time (output is gitignored);
  fresh clones get it automatically via `make dev` / `make build`.
- Adapter tests (Phase 2+) run against saved fixture payloads; live network calls only in a
  manual opt-in suite, never CI.

## Design system — "Ink & Iris", dark-first

- Tokens live in `client/src/theme/tokens.css` (Tailwind `@theme`). Utilities: `bg-bg`,
  `bg-surface`, `bg-raised`, `border-line`, `text-ink`, `text-muted`, `bg-accent`,
  `text-accent-text`, `bg-accent-soft`, `text-on-accent`, `bg-ok`, `bg-warn`, `bg-danger`,
  `font-serif` (Newsreader), `font-sans` (Inter), `font-mono` (JetBrains Mono),
  `rounded-card` (12px), `rounded-control` (8px).
- **No pill shapes — ever.** `rounded-full` / `border-radius: 999px` is banned on tags,
  badges, counts, and buttons (use `rounded-control`). True circles (status dots, avatars)
  are fine. Guard test: `client/src/app/ui/design-rules.spec.ts`.
- Fonts are self-hosted in `client/public/fonts/` — no CDN requests at runtime.

## Conventions

- **Almost never write code comments.** Code must explain itself through naming and
  structure. A comment is justified only for genuinely high-complexity code (a non-obvious
  algorithm, a constraint the code cannot express). Never comment what a line does, where
  code came from, or why a change is correct.
- Angular components always use separate template files (templateUrl) — never inline
  template strings; component-specific styles (rare — Tailwind utilities live in the
  markup) go in a colocated .css via styleUrl, never inline styles arrays.
- Commit messages: imperative subject; end with
  `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`.
- Every user-owned entity carries `user_id` — multi-user from day one, no shortcuts.
- Prompt-injection boundary (Phase 3+): trusted user/config data in the system turn;
  scraped postings and inbound email always in the user turn.
- Secrets (API keys, webhook tokens) are encrypted at rest and never returned to the client
  in plaintext.
- IMPORTANT: ALWAYS keep code as simple as possible, simple code wins over complicated code 99% of the time, 
  the only time to write complex things is to save complexity or space on large datasets
  on small things it does not matter
