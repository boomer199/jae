# Phase 7 — Application Materials (design)

**Status:** Approved in brainstorming (2026-07-30). Next: implementation plan.
**Goal:** On a button press for a specific job, generate (1) a **tailored résumé** that is a
pixel-identical in-place edit of the user's real résumé, (2) a **cover letter** in the user's own
voice where every sentence is grounded in their past writing, and (3) an answer to a **custom
application question** under the same grounding rule. Résumé + cover letter are downloadable as PDF
and stored; the custom answer is copy-paste text.

## Non-negotiable principles
1. **Résumé formatting is sacred.** The output is the user's own DOCX with only *words* changed —
   identical fonts, margins, spacing, and page count. "From across the room, no difference." If we
   cannot guarantee this for a given generation, we **flag it** rather than ship it.
2. **Never fabricate.** Résumé tailoring rewords *true* bullets to foreground job-relevant detail;
   it never invents experience, and (v1) never adds, drops, or reorders bullets.
3. **Every cover-letter/answer sentence is earned.** Each generated sentence must map closely to a
   real piece of the user's writing; unmapped sentences are cut. Short-and-real over long-and-generic.
4. **Human-in-the-loop + budget-gated.** Nothing is sent anywhere; the user downloads/edits. Every
   generation is a metered AI call behind the existing budget gate + cost-confirm dialog.

---

## Architecture overview
Three generators sharing storage, UI, PDF export, and the existing drafting/AI + budget infra:

- Reuse: `drafting/ai.py` (`build_system_prompt`, `draft_one`), `drafting/background.py`
  (`run_drafting` async run + `NoApiKeyError`/budget checks), `budget` gating, the `jae-cost-confirm-dialog`
  UI, `WritingSample` (kinds `cover_letter`/`outreach`/`bio`), `CandidateProfile` (facts/resume_text).
- New box deps: `python-docx` (edit DOCX runs), **LibreOffice headless** (`soffice --convert-to pdf`),
  `pypdf` (page count). Added to `pyproject` + `bootstrap.sh` (apt `libreoffice-core`/`libreoffice-writer`).

## Data model
- **`ResumeDocument`** — `user_id` (unique), `filename`, `docx` (LargeBinary), `uploaded_at`. The
  user's base résumé; re-parsed on each generation (no derived structure persisted).
- **`CoverLetterTemplate`** — `user_id` (unique, nullable), `docx` (LargeBinary). Optional DOCX whose
  header/date/salutation/closing frame the generated body. Absent → a clean built-in default template.
- **`PreparedMaterial`** — `user_id`, `application_id`, `kind` (`tailored_resume|cover_letter|qa`),
  `content` (JSON: generated text + audit map — per-bullet rephrase map for résumés, per-sentence
  source map for letters), `docx`/`pdf` (LargeBinary, null for `qa`), `model`, `prompt_version`,
  `status` (`ok|needs_review`), `generated_at`, `user_edited`. `question` (String, for `qa`).
- Cover-letter/variety knowledgebase = existing `WritingSample` rows (`cover_letter` + `outreach`/`bio`).
- Files stored as DB blobs (PDFs ~50–200 KB — fine in Postgres, survives box replacement).

---

## Feature 1 — Base résumé upload (one-time)
`POST /api/materials/resume` (multipart DOCX). Validates it's a real single-column DOCX (reject PDF
with a clear message: "Upload a .docx — we edit it in place to keep your formatting identical").
Stores it. `GET /api/materials/resume` returns metadata + a download of the original. Surfaced in
Settings → a new "Application materials" section (upload résumé, manage cover-letter template +
writing samples).

## Feature 2 — Résumé tailoring (the hard part)
`POST /api/applications/{id}/materials/resume` (cost-confirmed). Pipeline:
1. **Parse** the base DOCX (`python-docx`) into an ordered list of paragraphs with indices + text +
   run structure. Render the *original* DOCX→PDF once to capture the **baseline page count**.
2. **Tailor (AI).** Prompt Claude (strong model) with: the full résumé as indexed paragraphs, the job
   posting, and instructions — *for each experience bullet only, return a reworded version that (a)
   foregrounds the true details this job cares about, (b) invents nothing, (c) fits within N
   characters (the original bullet's length ± small tolerance).* Output = `{paragraph_index:
   new_text}`, bullets only (contact/headers/section titles untouched).
3. **Apply in place.** For each targeted paragraph, replace the text **within its existing runs**
   (preserve intra-paragraph formatting like a bold lead-in); never touch styles, margins, or spacing.
4. **Render + verify.** DOCX→PDF; count pages. If `pages > baseline`, **auto-tighten**: re-prompt the
   longest offending bullets with a stricter length budget (≤ 2 retries). If it still overflows, save
   with `status=needs_review` and surface a clear "couldn't preserve one page — review before use"
   warning; the user can still download.
5. **Store** DOCX + PDF as a `PreparedMaterial(kind=tailored_resume)` on the application, with the
   per-bullet before/after map in `content` for transparency.

**Length-budget rationale:** in-place + length-matched is the only combination that preserves both
"no fabrication" and "one page = one page." Reordering/dropping (which shift layout) are explicitly
out of scope for v1.

## Feature 3 — Cover letter (voice-grounded)
`POST /api/applications/{id}/materials/cover-letter` (cost-confirmed). Two AI passes:
1. **Draft** — `build_system_prompt`-style grounding in the user's `cover_letter` samples (voice) +
   `CandidateProfile` + the job posting → a first draft.
2. **Map-or-cut** — split the draft into sentences; give Claude the draft + the full knowledgebase and
   ask, per sentence, for its closest supporting source excerpt + a match rating. **Sentences below a
   closeness threshold are dropped.** Store the surviving sentence→source map in `content` (auditable).
   Uses Claude for semantic matching — no separate embeddings dependency.
3. **Render** the surviving body into the `CoverLetterTemplate` DOCX (or the default), inject
   contact/date/salutation from the profile + job, DOCX→PDF, store as `PreparedMaterial(kind=cover_letter)`.

If the knowledgebase is thin, few sentences survive → a short letter. That is correct behavior; the UI
says so ("N of M sentences matched your writing — add more samples for longer letters").

## Feature 4 — Custom question
`POST /api/applications/{id}/materials/answer` `{question}` (cost-confirmed). Same draft → map-or-cut
generator as the cover letter, minus rendering. Returns **copy-paste text** + the sentence→source map.
Stored as `PreparedMaterial(kind=qa)` with the `question`.

---

## UX
- **Entry points:** on the **job detail** (reached from the Inbox) and mirrored on the **application
  detail** once tracked — a "Materials" panel with three actions: *Generate résumé · Generate cover
  letter · Answer a question* (the last opens a text box).
- **Flow per action:** click → cost-confirm dialog (estimated spend) → background generation with a
  progress state (reuse the drafting run/progress pattern) → result card: for résumé/letter a **PDF
  download** (+ DOCX) and the `needs_review`/match-count note; for a question, the answer text with a
  **Copy** button. Re-generate replaces the stored material (keeping human edits is a later nicety).
- **Empty/blocked states:** no base résumé → prompt to upload in Settings; no API key / over budget →
  the existing gated messaging.
- Ink & Iris, no pills; buttons are `jae-button`; reuse `jae-cost-confirm-dialog`.

## Cost / models
Strong model (Sonnet/Opus tier) — quality matters more than cost here; still budget-gated + per-call
confirmed. Résumé = 1 call (+ ≤2 tighten retries); cover letter/answer = 2 calls (draft + map). Logged
to `SpendLog` under a new source (`materials`).

## Testing
- Résumé: fixture DOCX → tailoring with a stubbed AI returns fixed rephrasings → assert output DOCX has
  the new text, unchanged styles/paragraph count, and (with a real `soffice` in CI, else mocked) the
  page count guard triggers `needs_review` on a forced overflow. Never-fabricate is prompt-enforced +
  covered by asserting only targeted paragraphs change.
- Cover letter/answer: stubbed AI; assert unmapped sentences are dropped and the source map is stored;
  thin-KB → short output; multi-user isolation on all endpoints.
- Frontend: the Materials panel renders actions, cost-confirm, progress, PDF-download and copy states
  from a mocked service; no-pill guard.

## Risks & mitigations
- **LibreOffice render fidelity / box weight.** Standard single-column DOCX renders faithfully;
  LibreOffice is a large apt install (note in bootstrap; it does not need to run under the web worker
  — generation is a background job). Dev needs it too (or mock `soffice` in tests).
- **Intra-paragraph run replacement** losing a bold lead-in — handled explicitly in step 3; covered by
  a test with a bold-lead bullet.
- **Length overflow** — the auto-tighten + page-count guard + `needs_review` flag guarantees we never
  silently ship a résumé that doesn't match.
- **Thin knowledgebase** — expected; surfaced honestly in the UI.

## Out of scope (v1 / YAGNI)
Networking/outreach (Phase 8), multiple base résumés, bullet reordering/dropping, ATS keyword scoring,
PDF-source résumés, editing generated files in-app (download + edit externally for now), version history.
