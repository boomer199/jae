# Dashboard Home Page — Implementation Plan

> **For agentic workers:** implement task-by-task; each task ends green (`make test` + `make lint`
> for backend, `pnpm exec ng test`/`ng lint` for frontend) and is committed separately.

**Goal:** Replace the empty `/dashboard` stub with a "morning briefing" home page backed by one
new aggregate endpoint. Full design: `docs/superpowers/specs/2026-07-30-dashboard-design.md`.

**Architecture:** One server-side aggregate endpoint `GET /api/dashboard` (≈7 scoped queries) →
one Angular component fetch → tiles + action lists + status readouts, built from existing Ink &
Iris primitives. No new deps, no schema/migration.

## Global Constraints (copy verbatim)
- Every hand-written source file opens with a ≤3-line header comment; inline comments stay rare.
- Backend: `make test` + `make lint` (ruff check, ruff format --check, mypy) green before commit.
- Frontend: `cd client && pnpm exec ng test --watch=false` + `pnpm exec ng lint` green before commit.
- **No pill shapes** (`rounded-full`/999px) on tags/badges/counts/buttons — `rounded-control`/`rounded-card` only; `design-rules.spec.ts` guards this.
- All queries scoped by `current_user_id()`; datetimes serialize via the existing `UTCDateTime` field.
- Contract is generated: after the endpoint lands, `make codegen` regenerates `openapi.json` +
  `client/src/app/api/` — never hand-edit the client; codegen must be idempotent.

---

### Task 1: `GET /api/dashboard` aggregate endpoint (backend)

**Files:**
- Create: `src/jae/api/dashboard.py` (blueprint) — register in `src/jae/api/__init__.py`.
- Create/extend: `src/jae/api/schemas/dashboard.py` (marshmallow schemas).
- Modify: `src/jae/api/spend.py` — extract the `/api/spend/status` computation into a shared
  helper (e.g. `spend_status_payload(user_id) -> dict`) so both endpoints call it (no duplication).
- Test: `tests/test_dashboard.py`.

**Interfaces — Produces:** `GET /api/dashboard` (operationId `getDashboard`, `@jwt_required`)
returning the payload in the spec's data contract: `generated_at`, `counts` {new_jobs,
active_applications, followups_due, emails_unread, favorites}, `pipeline` [{stage_key, stage_name,
group, order, count}], `top_matches` [{job_id, company, title, ai_score, deterministic_score,
location, apply_url}] (≤6, ORDER BY ai_score DESC NULLS LAST, deterministic_score DESC),
`followups_due` [{followup_id, application_id, company, title, due_at, kind}] (≤6, due now, ORDER BY
due_at), `budget` (fields from `spend_status_payload`).

**Implementation notes (verify against current code, don't guess):**
- Confirm the "closed"/terminal stage marker (`Stage.group` values or `Stage.closed_reason`) from
  the stage seed (`src/jae/pipeline/stages.py` / `stages.py` API) and reuse it for
  `active_applications` + `pipeline[].group`. `pipeline` LEFT JOINs stages so empty stages show 0,
  ordered by `Stage.order`.
- `emails_unread` reuses the exact predicate behind `GET /api/emails/unread-count`
  (`src/jae/api/emails.py`) — factor a shared helper if cleaner, else mirror it.
- `top_matches` ordering must match the Inbox's `sort=ai_score` behavior in `src/jae/api/jobs.py`.
- Each sub-aggregate is one bounded query; do not loop per row.

**Steps (TDD):**
- [ ] Write `tests/test_dashboard.py`: seed one user with jobs (mixed `review_status`, mixed
  ai/deterministic scores incl. some null), applications across ≥2 stages (one empty stage), a due
  and a not-due follow-up, ≥1 favorite, spend logs. Assert: counts correct; `pipeline` includes the
  empty stage, ordered by `order`; `top_matches` respects ai_score-desc-nulls-last + limit;
  `followups_due` only-due + ordered + limited; `budget` equals `GET /api/spend/status`. Add a
  **multi-user isolation** case: a second user's rows never appear. Run → fails (no endpoint).
- [ ] Extract `spend_status_payload(user_id)` in `spend.py`; point `/api/spend/status` at it; run
  spend tests → still green.
- [ ] Implement `dashboard.py` + schemas; register blueprint. Run `tests/test_dashboard.py` → pass.
- [ ] `make test` + `make lint` → green. Commit.

### Task 2: Regenerate the API client

**Files:** Modify (generated): `openapi.json`, `client/src/app/api/**` (incl. new `DashboardService`).

**Steps:**
- [ ] `make codegen`; run twice, confirm `git status` clean the second time (idempotent).
- [ ] Commit the generated diff separately ("chore: codegen dashboard endpoint").

### Task 3: Dashboard component (frontend)

**Files:**
- Modify: `client/src/app/pages/dashboard.component.ts` (+ its `templateUrl` html) — replace the
  stub body, keep the file + route.
- Test: `client/src/app/pages/dashboard.component.spec.ts`.

**Interfaces — Consumes:** `DashboardService.getDashboard()` (generated in Task 2) → the `Dashboard`
model.

**Implementation notes:** Mirror `pages/emails/emails.component.ts` (standalone, OnPush, zoneless,
signals). `inject(DashboardService)`; fetch in constructor; `data = signal<Dashboard|null>(null)`,
`loading = signal(true)`, `loadError = signal<string|null>(null)`. `computed()` for budget percent,
the summary line, and pipeline segment widths. Layout + states per the spec (stat-tile row; left =
top-matches + follow-ups action lists; right = pipeline segmented bar + budget meter). Reuse
`jae-stat-tile`, `jae-card`, `jae-score-badge`, `jae-empty-state`, `jae-skeleton`; budget/pipeline
bars use the automation-panel `bg-raised` track + inner accent-fill idiom (NOT pills). `routerLink`
tiles/rows to `/inbox`, `/pipeline`, `/emails`, `/favorites` (confirm exact paths in `app.routes.ts`).

**Steps (TDD):**
- [ ] Write `dashboard.component.spec.ts`: with a mocked `DashboardService`, assert tiles + list
  rows render from a sample payload; loading → skeletons; empty lists → `jae-empty-state`; error →
  inline message. Run → fails.
- [ ] Implement component + template. Run component spec → pass.
- [ ] `cd client && pnpm exec ng test --watch=false` (incl. `design-rules.spec.ts` no-pill guard) +
  `pnpm exec ng lint` → green. Commit.

---

## Self-review checks
- Spec coverage: tiles, pipeline, top matches, follow-ups due, budget — each has a payload field +
  a render step. ✅
- No new migration (read-only endpoint). ✅
- Budget math single-sourced (Task 1 extracts the shared helper). ✅
- Type consistency: `getDashboard` payload field names identical across spec, endpoint schema, and
  component consumption.
