# Phase 7 — Application Materials Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development to
> implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Per-application, on a button press: generate a pixel-identical in-place tailored résumé
(from the user's DOCX), a voice-grounded cover letter (every sentence mapped to the user's writing),
and answers to custom application questions under the same grounding rule. Résumé + letter download
as PDF and are stored; answers are copy-paste text.

**Architecture:** A new `src/jae/materials/` package (docx editing, PDF render, the two AI pipelines,
a background runner mirroring `drafting/background.py`) + a `src/jae/api/materials.py` blueprint (file
upload/download + estimate/run/progress, mirroring `api/drafting.py`) + a `PreparedMaterial`/
`ResumeDocument`/`CoverLetterTemplate` schema. Frontend: a reusable "Materials" panel on the
application-detail screen + a base-résumé/template upload in Settings. Full spec:
`docs/superpowers/specs/2026-07-30-phase7-application-materials-design.md`.

**Tech Stack:** Python 3.12 / Flask-Smorest / SQLAlchemy + Alembic; `python-docx` (edit runs),
LibreOffice headless (`soffice --convert-to pdf`), `pypdf` (page count); Anthropic SDK via the
existing `scoring.ai.make_client`; Angular 22 signals + generated client.

## Global Constraints (verbatim)
- Every hand-written source file opens with a ≤3-line header comment; inline comments stay rare.
- Backend green before commit: `make test` + `make lint` (ruff check, ruff format --check, mypy **strict**).
- Frontend green before commit: `cd client && pnpm exec ng test --watch=false` + `pnpm exec ng lint`
  (run via `make`/node@24; raw `pnpm ng` trips the Node-version check).
- **No pill shapes** (`rounded-full`); Ink & Iris tokens; `jae-button` (variants primary/ghost/danger).
- Every query scoped by `current_user_id()`; datetimes serialize via `UTCDateTime`
  (`src/jae/api/schemas/fields.py`).
- Prompt-injection boundary: the user's own résumé/writing/profile go in the **system** turn; the
  scraped **job posting** goes in the **user** turn (mirror `drafting/ai.py`).
- Never fabricate résumé content; never add/drop/reorder bullets (v1) — rephrase in place only.
- Contract is generated: after backend endpoints land, `make codegen`; never hand-edit `client/src/app/api`.
- Commit trailer: `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`. Local commits only; no push.

## File Structure
- Create `src/jae/materials/__init__.py`, `render.py` (DOCX→PDF + page count), `docx_edit.py`
  (parse + in-place rephrase), `resume.py` (tailoring pipeline), `letter.py` (cover-letter + Q&A
  two-pass generator), `estimate.py`, `background.py` (threaded runner).
- Create `src/jae/api/materials.py` (blueprint) + `src/jae/api/schemas/materials.py`.
- Modify `src/jae/core/models.py` (3 tables) + a migration; `src/jae/api/__init__.py` (register);
  `src/jae/config.py` (raise `MAX_CONTENT_LENGTH`); `pyproject.toml` (deps + mypy overrides);
  `deploy/bootstrap.sh` (apt `libreoffice`).
- Frontend: create `client/src/app/pages/application-detail/materials-panel.component.{ts,html}` +
  `settings/sections/materials.component.{ts,html}`; modify `application-detail.component.html`
  (mount panel), `settings.component.ts` (rail entry), `app.routes.ts` (settings route).

---

### Task 1: Box deps + DOCX→PDF render + page-count helper

**Files:** Modify `pyproject.toml`, `deploy/bootstrap.sh`, `src/jae/config.py`. Create
`src/jae/materials/__init__.py`, `src/jae/materials/render.py`. Test `tests/materials/test_render.py`
+ fixture `tests/materials/fixtures/one_page.docx`.

**Interfaces — Produces:**
- `render.docx_to_pdf(docx_bytes: bytes) -> bytes` — runs `soffice --headless
  --convert-to pdf --outdir <tmp> <tmp.docx>` in a temp dir with a private `-env:UserInstallation`
  profile (so concurrent renders don't collide); raises `RenderError` on failure.
- `render.page_count(pdf_bytes: bytes) -> int` — via `pypdf.PdfReader`.
- Marker `render.soffice_available() -> bool` so tests can skip/mocked when LibreOffice is absent.

**Steps (TDD):**
- [ ] Add `python-docx>=1.1`, `pypdf>=4.0` to `[project].dependencies`; add `docx`/`pypdf` to the
  mypy `ignore_missing_imports` overrides; `uv lock`. Add `libreoffice-writer` to the `bootstrap.sh:17`
  apt line. Raise `MAX_CONTENT_LENGTH` in `config.py` to `10 * 1024 * 1024` (résumé DOCX headroom).
- [ ] Write `tests/materials/test_render.py`: build a one-paragraph DOCX in-memory with `python-docx`,
  `docx_to_pdf` it, assert `page_count == 1` and the PDF starts with `%PDF`. Guard the render test with
  `@pytest.mark.skipif(not render.soffice_available())` so CI without LibreOffice still passes; add a
  separate `page_count` test on a committed fixture PDF that always runs. Run → fails.
- [ ] Implement `render.py`. Run → passes. `make lint` (add libs to mypy overrides). Commit.

### Task 2: Data model + migration

**Files:** Modify `src/jae/core/models.py`. Create the Alembic migration. Test
`tests/materials/test_models.py`.

**Interfaces — Produces (SQLAlchemy models):**
- `ResumeDocument`: `id`, `user_id` (FK, **unique**), `filename` (String255), `docx`
  (`LargeBinary`), `uploaded_at`.
- `CoverLetterTemplate`: `id`, `user_id` (FK, **unique**), `docx` (`LargeBinary`), `uploaded_at`.
- `PreparedMaterial`: `id`, `user_id` (FK, index), `application_id` (FK, index), `kind`
  (String32: `tailored_resume|cover_letter|qa`), `question` (Text, nullable), `content` (JSON:
  `{text, map}`), `docx` (LargeBinary, nullable), `pdf` (LargeBinary, nullable), `model` (String64),
  `prompt_version` (String16), `status` (String16: `ok|needs_review`), `user_edited` (Boolean,
  server_default false), `generated_at`. Index `(user_id, application_id)`.

**Steps (TDD):**
- [ ] Write `tests/materials/test_models.py`: create a user + application, insert one of each model,
  round-trip the `docx` bytes + `content` JSON. Run → fails.
- [ ] Add the three models (mirror existing model style; `LargeBinary` from sqlalchemy; boolean
  server_default via `sa.false()` per the Postgres lesson). Generate the migration against local
  Postgres (`DATABASE_URL=postgresql+psycopg://postgres@localhost:5433/<freshdb> flask db migrate`),
  review it contains only the 3 tables. Run tests → pass. Apply on a fresh SQLite + `db check` (no
  drift, both dialects). Commit.

### Task 3: Base résumé + template upload/download endpoints (establishes the file pattern)

**Files:** Create `src/jae/api/materials.py`, `src/jae/api/schemas/materials.py`. Modify
`src/jae/api/__init__.py`. Test `tests/materials/test_materials_upload_api.py`.

**Interfaces — Produces (blueprint `Materials`, `url_prefix="/api/materials"`):**
- `POST /api/materials/resume` — multipart DOCX → stores/replaces `ResumeDocument`. Validates the
  content-type/magic bytes are DOCX (a zip starting `PK` with `word/`), rejects with 422 + a clear
  message ("Upload a .docx so we can keep your formatting identical") on PDF/other. Returns metadata.
- `GET /api/materials/resume` — metadata (`{filename, uploaded_at}`) or 404.
- `GET /api/materials/resume/download` — the original DOCX as
  `Content-Disposition: attachment; filename=...`, `application/vnd.openxmlformats-...`.
- Same trio for `POST/GET /api/materials/cover-letter-template` (optional).

**Steps (TDD):** file-upload/download is NEW here — use `request.files` (flask-smorest passes the
multipart body through; document the operation with `@blp.doc` manually since marshmallow won't
model the binary) and Flask's `send_file`/`Response` for download.
- [ ] Write the test: POST a fixture DOCX (as multipart) → 200; GET metadata → filename; GET download
  → bytes match + correct content-type; POST a PDF → 422; a second user can't see the first's résumé.
  Run → fails.
- [ ] Implement the endpoints + `ResumeDocumentSchema`/metadata schema; register the blueprint in
  `api/__init__.py`. Run → pass. `make codegen` (idempotent). Commit.

### Task 4: In-place DOCX rephrase engine (pure, no AI)

**Files:** Create `src/jae/materials/docx_edit.py`. Test `tests/materials/test_docx_edit.py`.

**Interfaces — Produces:**
- `parse_paragraphs(docx_bytes) -> list[Paragraph]` where `Paragraph = {index:int, text:str,
  is_bulletish:bool}` (`is_bulletish` = list style or leading bullet glyph — a hint for the AI).
- `apply_rephrasings(docx_bytes, rephrasings: dict[int, str]) -> bytes` — for each paragraph index,
  set the paragraph's text to the new value **preserving run-0's character formatting** (write new
  text into the first run, blank subsequent runs); never touch paragraph/section properties (style,
  indent, list numbering, margins). Ignore indices that don't exist.

**Steps (TDD):**
- [ ] Write the test: build a DOCX with a heading, a bold-lead bullet, and two plain bullets;
  `parse_paragraphs` returns correct indices/text/`is_bulletish`; `apply_rephrasings({2:"New text"})`
  changes only paragraph 2's text, leaves paragraph count, styles, and the heading unchanged, and
  keeps run-0's font/size. Run → fails.
- [ ] Implement. Run → pass. Commit. (Note in the header comment: lead-in-bold preservation across
  runs is v1-simplified to run-0 formatting; the AI is told to include any lead-in label in its text.)

### Task 5: Résumé tailoring pipeline (AI + render + page guard)

**Files:** Create `src/jae/materials/resume.py`. Test `tests/materials/test_resume_pipeline.py`.

**Interfaces — Consumes:** `docx_edit`, `render`, `scoring.ai.make_client`, `CandidateProfile`.
**Produces:** `tailor_resume(client, base_docx, job, profile, *, model) -> TailorResult` where
`TailorResult = {docx: bytes, pdf: bytes, status: "ok"|"needs_review", bullet_map: list[{index,
before,after}]}`.

**Logic:** render base→baseline page count; build system prompt (résumé paragraphs indexed +
"rephrase experience bullets only, foreground true job-relevant detail, invent nothing, each ≤ its
original length") in the trusted turn, job posting (`job.description[:1500]`) in the user turn; one
structured Anthropic call → `{index:new_text}` (mirror `draft_one`'s `output_format`/adaptive-thinking
call); `apply_rephrasings`; render→count; if `> baseline`, re-prompt the longest offenders with a
tighter budget (≤2 retries); if still over → `status="needs_review"`. Returns bytes (no ORM/DB here,
so it's thread-safe and unit-testable).

**Steps (TDD):**
- [ ] Test with a **stubbed client** returning a fixed `{index:new_text}` map: assert the output DOCX
  carries the new bullet text and identical paragraph count; assert a forced-overflow stub (very long
  text + `soffice` present, else monkeypatch `page_count`) yields `status="needs_review"`; assert
  non-bullet paragraphs are never in the map the prompt targets. Run → fails.
- [ ] Implement. Run → pass. `make lint`. Commit.

### Task 6: Cover-letter + Q&A two-pass generator

**Files:** Create `src/jae/materials/letter.py`. Test `tests/materials/test_letter_pipeline.py`.

**Interfaces — Produces:**
- `generate_grounded(client, *, kind, job, profile, samples, question=None, model) ->
  GroundedResult` = `{sentences: list[{text, source_title, score}], dropped: int}`. Pass 1 drafts
  (grounded in `samples` of kind cover_letter + profile + `resume_text`, job in user turn); pass 2
  gives the draft + the full knowledgebase and returns per-sentence closest-source + score; keep
  `score >= THRESHOLD`, count the rest as `dropped`.
- `render_cover_letter(sentences, template_docx|None, profile, job) -> (docx, pdf)` — inject the kept
  body into the template DOCX (or a built-in default), fill contact/date/salutation, render to PDF.

**Steps (TDD):**
- [ ] Test with stubbed client: pass-1 returns 4 sentences, pass-2 marks 1 below threshold → result
  has 3 `sentences` + `dropped==1` and the source map is populated; thin `samples` → mostly dropped;
  `render_cover_letter` with no template produces a 1-page PDF containing the kept sentences. Q&A
  (`kind="qa"`, `question` set) returns text with no render. Run → fails.
- [ ] Implement. Run → pass. Commit.

### Task 7: Estimate + background runner + run/progress/list/download endpoints

**Files:** Create `src/jae/materials/estimate.py`, `src/jae/materials/background.py`. Modify
`src/jae/api/materials.py`. Test `tests/materials/test_materials_run_api.py`.

**Interfaces — Produces:**
- `estimate.estimate_material(user_id, kind) -> {kind, model, est_cost_usd}` (résumé=1 call,
  letter/qa=2; price via the same `MODEL_PRICES` approach as `drafting/estimate.py`).
- `background.start_run(app, user_id, application_id, kind, *, question=None) -> token` +
  `background.progress(token, *, user_id) -> dict|None`, mirroring `drafting/background.py` (daemon
  thread, `_RUNNING_USERS` single-run guard, `NoApiKeyError`/`UnknownModelError`). `_execute` builds
  the AI client, runs `resume.tailor_resume` or `letter.*`, writes a `PreparedMaterial` +
  `SpendLog(source="materials")`, updates the progress registry.
- Endpoints: `GET /api/materials/estimate?kind=`, `POST /api/applications/<id>/materials/run`
  `{kind, question?}` → 202 `{token}` (409 if already running, 422 no key / no base résumé for
  résumé kind), `GET /api/materials/run/<token>`, `GET /api/applications/<id>/materials` (list, newest
  first), `GET /api/materials/<id>/download?format=pdf|docx`.

**Steps (TDD):** mirror `api/drafting.py` + `test` for drafting.
- [ ] Test the full flow with a stubbed client: estimate → run (202+token) → progress goes
  running→done → the application lists one `PreparedMaterial` → download returns the PDF bytes;
  résumé-kind with no `ResumeDocument` → 422; second user can't run against the first's application
  or download the first's material. Run → fails.
- [ ] Implement. Run → pass. `make codegen`. `make lint`. Commit.

### Task 8: Settings upload UI (base résumé + cover-letter template)

**Files:** Create `client/src/app/pages/settings/sections/materials.component.{ts,html}`. Modify
`settings.component.ts` (rail), `app.routes.ts` (`settings/materials`). Test
`materials.component.spec.ts`.

**Interfaces — Consumes:** the generated `MaterialsService` (upload/get résumé + template).

**Steps (TDD):**
- [ ] Spec (mock service): renders an upload control; on file select calls the résumé upload; shows
  the stored filename after; shows a validation message on a rejected upload. Run → fails.
- [ ] Implement (standalone, OnPush, signals; `<input type="file" accept=".docx">`; `jae-button`;
  Ink & Iris, no pills). Run → pass. `pnpm exec ng lint`. Commit.

### Task 9: Materials panel on application detail

**Files:** Create `client/src/app/pages/application-detail/materials-panel.component.{ts,html}`.
Modify `application-detail.component.html` (mount a `<section class="mt-8">`). Test
`materials-panel.component.spec.ts`.

**Interfaces — Consumes:** `MaterialsService` (estimate/run/progress/list/download). Mirror the
estimate→cost-confirm→run→poll flow in `pages/followups/followups.component.ts` and the
`jae-cost-confirm-dialog` usage.

**Steps (TDD):**
- [ ] Spec (mock service): renders three actions (*Generate résumé · Generate cover letter · Answer a
  question*); clicking one opens `jae-cost-confirm-dialog` with the estimate; confirm starts the run
  and shows a progress state; on done, a résumé/letter row shows a **Download PDF** link and a
  `needs_review` note when flagged; the answer action shows a text box → result with a **Copy**
  button; existing materials list newest-first. Run → fails.
- [ ] Implement (standalone, OnPush, signals; reuse the followups poll pattern; `input()` for the
  `applicationId`; no pills). Run whole client suite incl. `design-rules.spec.ts` → pass.
  `pnpm exec ng lint`. Commit.

### Task 10: Mount Materials on job detail (auto-track on generate)

**Files:** Modify `client/src/app/pages/job-detail/job-detail.component.{ts,html}` + its spec.

**Interfaces — Consumes:** the reusable `materials-panel.component` (Task 9); `ApplicationsService`
(the existing track/create-application call used by inbox triage) to resolve a job's application.

**Behavior:** Show the Materials panel on job-detail. If the job is already tracked, pass its
`applicationId`. If not, the Generate action first calls the existing **track** endpoint to create the
application for this job, then runs generation against the returned `applicationId` — a transparent
one-time auto-track with a subtle "Tracked ✓" confirmation. (This honors the "generate from the inbox
job" flow; materials still attach to the resulting application.)

**Steps (TDD):**
- [ ] Spec (mock services): on an untracked job, clicking Generate calls track → then run with the
  returned application id; on an already-tracked job it runs directly. Run → fails.
- [ ] Implement (reuse the panel; resolve/track step in front of the run). Run client suite → pass.
  `pnpm exec ng lint`. Commit.

---

## Self-review
- **Spec coverage:** résumé in-place tailoring + page guard (T4,T5), cover letter sentence-mapping
  (T6), Q&A (T6/T7), DOCX upload + PDF download + storage (T2,T3,T7), buttons on application detail +
  cost-confirm/budget gate (T9), settings upload (T8), new deps/box (T1). ✅
- **Type consistency:** `tailor_resume`/`generate_grounded`/`render_*` signatures are consumed only
  by `background._execute`; `PreparedMaterial` field names match across model (T2), schema (T3/T7),
  and panel (T9). `kind` values `tailored_resume|cover_letter|qa` are identical everywhere.
- **Placeholders:** none — hard logic (render, docx_edit, pipelines, upload/download) is specified;
  boilerplate references the exact file to mirror (`drafting/background.py`, `api/drafting.py`,
  `followups.component.ts`, `favorites.py`).
- **Ordering/risk:** T1–T2 are foundation; T4–T6 are pure/unit-testable (no AI/DB) and de-risk the
  hard parts before the T7 wiring; frontend (T8–T9) last. LibreOffice-dependent assertions are
  `skipif`-guarded so CI without it still passes (flag: confirm CI has LibreOffice or keep those
  guarded).

## Open scoping notes (surface to the human before/at execution)
- **Generating from an untracked inbox job:** RESOLVED — panel on **application detail** (Task 9) AND
  **inbox job-detail with auto-track** (Task 10). Materials attach to the application either way.
- **CI + LibreOffice:** if the CI image lacks LibreOffice, the render assertions stay `skipif`-guarded
  and real render fidelity is verified locally + on the box. Decide whether to add it to CI.
