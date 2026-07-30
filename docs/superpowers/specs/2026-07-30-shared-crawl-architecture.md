# Shared-Crawl Job Architecture — Future Phase (design record)

**Status:** Deferred / future phase (the "last stage"). Not scheduled. This is a decision record,
not an implementation spec — it captures the target architecture and the reasoning so a future
brainstorm → spec → plan can start from here. Do NOT implement without a fresh brainstorm pass.

**Date:** 2026-07-30 · **Owner decision:** Everett (raised the idea; chose to spec-for-later).

---

## Motivation

Discovery today is **per-user**. `job`, `raw_job`, and `import_run` all carry `user_id`, and each
user's scheduled discovery scrapes the sources *that user* configured, storing jobs under their
`user_id`. If two users watch the same ATS board (e.g. Stripe's Greenhouse), it is scraped and
stored **once per user**. Scraping cost scales `O(users × sources-each)` and storage `O(users ×
jobs)`. Past ~10 users with overlapping targets this is largely redundant work.

## Target architecture: shared crawl + per-user overlay

Scrape each source **once, globally**, on a fixed cadence (~30–60 min), into a **shared job
catalog**. Each user sees a filtered, per-user-scored **view** of that catalog. New cost:
scraping `O(unique sources)`, storage `O(unique jobs)`. Side benefits: one consistent freshness
cadence and accurate **global** stale-job delisting (a job is gone when the source drops it, not
per-user-guessed).

### What becomes global (shared, no `user_id`)
- **`job`** — the catalog row: `company`, `title`, `location`, `description`, `requirements`,
  `compensation`, `apply_url`, `source_key`, `source_job_id`, `dedup_hash`, `date_posted`,
  `discovered_at`, `last_seen_at`, `is_active`. Deduped by `dedup_hash` across the whole system.
- **`raw_job`**, **`import_run`**, **`import_run_source`** — crawl bookkeeping, global.
- **`job_source`** — already effectively a shared catalog of ~850 sources.

### What stays / becomes per-user (the overlay)
- **New: `job_user_state`** keyed `(user_id, job_id)` — holds everything currently denormalized
  onto the per-user `job` row: `review_status` (new/tracked/rejected), `deterministic_score`,
  `deterministic_breakdown`, `ai_score`, `ai_explanation`, `ai_strengths`, `ai_concerns`,
  `ai_flags`, `scored_at`, `location_is_us`, `role_type_id`. Rows created lazily when a user is
  first shown / scores a catalog job.
- **Unchanged (already per-user):** `favorite_company`, `watch_rule`, `application` (+ tags,
  notes, transitions), `follow_up(_rule)`, `notification_*`, `email_*`, `budget/schedule/settings`.

### Scraping model
- A **global scheduler** crawls the **union of sources any user cares about** — *not* all ~850
  for everyone. Running every adapter for nobody is *more* compute than today; the win is
  deduping overlap. A broad **default source set** ("all big-tech / unicorn / finance") can make
  the union wide by design so most users get strong coverage without hand-adding sources.
- Per-user "sources" become a **subscription/filter** over the global catalog (which sources +
  which role types/locations a user wants surfaced), not a private crawl target.

### Scoring (unchanged in shape)
- **Deterministic** and **AI** scoring stay **per-user** — both depend on the user's role_match /
  preferences / profile. Scoring compute is `O(users × relevant-jobs)` either way; the shared
  crawl saves **scraping + storage**, NOT scoring. AI scoring stays budget-gated per-user.
- Scoring writes to `job_user_state`, computed lazily for jobs that pass a user's filter (avoid
  scoring the whole catalog for every user — score on view/subscription match).

## Migration path (from the live per-user data)
1. Add global `job` catalog + `job_user_state`; backfill by collapsing existing per-user `job`
   rows on `dedup_hash` into one catalog row, moving the per-user score/triage columns into
   `job_user_state(user_id, job_id)`.
2. Repoint `application.job_id`, `notification_log.job_id`, `favorite_company` matching, etc. to
   the catalog `job.id` (dedup may merge ids — remap via `dedup_hash`).
3. Make `raw_job`/`import_run` global; switch the scheduler from per-user discovery to one global
   crawl over the union of subscribed sources.
4. Endpoints: `/api/jobs` (inbox) and the new `/api/dashboard` read `job` JOIN `job_user_state`
   for the current user instead of `job WHERE user_id`. Triage writes go to `job_user_state`.

## Tradeoffs / risks
- **Re-architecture of the core job model** + a live-data migration (the schema change is the
  hard part; the crawl change is comparatively mechanical).
- Dedup correctness across users is now load-bearing (a bad `dedup_hash` merges/splits catalog
  rows for everyone, not one user).
- Per-user relevance/subscription layer is new surface (which catalog jobs each user sees + gets
  scored).
- Scoring cost is unchanged — this does not reduce AI spend; it reduces crawl + storage.

## Recommendation
Right target architecture, and **cheaper to do now (1 user, tiny data) than after onboarding**.
But it is a distinct project — its own brainstorm → spec → plan → build — and should land before
scaling past a handful of users. Until then, the per-user model is fine. When picked up, start by
re-validating the `job` / `job_user_state` split and the dedup-merge migration against the then-
current schema.
