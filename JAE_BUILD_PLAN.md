# Job Application Engine (JAE) — Build Plan

> A ground-up rebuild of the agentic job-search system, combining the best of three
> prior codebases (Vialis, Job-Hunter-Pro, job-scraper-main) into one seamless,
> multi-user product with a modern UI.
>
> **Name:** Job Application Engine — **JAE** for short. (Python package: `jae`.)
> **Status:** Planning. Nothing built yet. This document seeds a fresh Claude Code session.
> **Author of record:** Everett Villiger. **This doc was drafted from a verified 3-repo audit.**

---

## 0. How to use this document

This is the master spec for a **new repository** built in a **new Claude Code session**. It is
intentionally exhaustive. Read it top-to-bottom once, then work phase-by-phase from
§13 (Roadmap).

**Three non-negotiable working agreements for the building session** (details in §12):

1. **UX-first.** Before implementing *any* screen or flow, stop and ask the user detailed
   questions about feel and flow (entry point, primary action, empty/loading/error/success
   states, what happens next). Never build a screen blind. The whole point of this rebuild is
   that it feels *seamless*.
2. **Ask before spending.** Any paid API call (Anthropic) must be gated behind an explicit,
   cost-estimated confirmation. This is a hard rule carried from the prior project.
3. **Human-in-the-loop.** The system prepares, drafts, and suggests. It never sends a message,
   submits an application, or reaches out to a contact autonomously. The final action is always
   the user's.

---

## 1. Vision & goals

### 1.1 What JAE is

A personal, multi-user **job-search copilot** that:

- **Discovers** jobs across many sources — including gated enterprise ATSes (Workday, etc.) that
  most tools can't reach.
- **Scores** them in two stages: a free, fully-customizable deterministic pass, then a paid AI
  pass that runs *only* on the best candidates.
- **Tracks** applications through a smooth, low-friction pipeline with tags and notes.
- **Prepares** tailored resumes and cover letters (grounded in the user's real writing).
- **Networks** — surfaces LinkedIn connections at target companies and drafts outreach.
- **Notifies** — runs on a schedule (light intraday keyword watches + twice-daily full AI batches)
  and pings you (Slack/Telegram/WhatsApp) the moment a favorite company posts a matching role.
- **Reads your email** — a dedicated inbox where rejections auto-close applications and anything
  important gets flagged.
- **Learns** from outcomes to improve scoring over time.

### 1.2 North-star principles

| Principle | What it means in practice |
|---|---|
| **Seamless & calm** | Few clicks, no dead ends, no 17-option dropdowns. Every state has an obvious next action. |
| **Configurable, not hardcoded** | Stages, scoring weights, sources, role types — all data, not enum values baked into code. |
| **Multi-user, multi-role** | Not "SWE-internship" shaped. One person hunting PM roles and another hunting SWE internships use the same app, each with their own config. |
| **Truthful AI** | Tailoring/drafting select and rephrase the user's real material; they never fabricate experience. |
| **Cost-disciplined** | The expensive AI only touches what the free pass already ranked highly. |
| **Private by default** | The user's data, API key, and writing samples are theirs; encrypted at rest, never shared. |

### 1.3 Who it's for

Initially Everett (CS/Math undergrad, hunting internships). Designed from day one so a second
user hunting full-time PM or finance roles works with zero code changes — because roles, stages,
and scoring are per-user configuration.

---

## 2. What we keep, borrow, and discard (from the audit)

A full 3-repo audit was performed. Verified conclusions:

### Keep the *ideas* from Vialis (reimplement in the new stack)
- **3-gate fuzzy dedup** (company similarity **AND** title token-overlap **AND** description
  overlap). Best dedup design found anywhere. The title gate stops "Backend Intern" merging into
  "Research Intern" at the same company.
- **Free pre-scoring gate + explicit spend confirmation.** Architecturally correct cost control.
- **Full audit log of state transitions** (with notes). No other repo had history.
- **Learning loops:** feedback aggregation, theme synthesis, and outcome-calibrated scoring
  (learning from what actually happened to applications). Unique to Vialis.
- **"Off-map transitions warn, never block"** philosophy. Already the right non-rigid model.
- **Description enrichment:** upgrade thin stubs to real job bodies before AI scoring.

### Borrow the *sources & mechanics* from job-scraper-main
- **Workday CxS** JSON endpoint (the crown jewel — see §7.3 and Appendix A).
- **SmartRecruiters, Eightfold, Phenom, Gem** ATS APIs.
- **VC boards** (a16z / Sequoia / YC) via anonymous CSRF extraction.
- **Amazon + Google** direct scrapers.
- **Per-ATS concurrency cap** (parallelize across ATSes, cap per shared host).
- **Word-boundary intern detection** and geo guards in filtering.
- **Auto-discovery** of a company's ATS from an apply URL.

### Borrow the *product patterns* from Job-Hunter-Pro
- **Data Sources page** — operational health dashboard.
- **Two-stage scoring** with customizable weight sliders (we extend it with per-slider intent
  text — §7.6).
- **`review_status` (triage) separate from pipeline `stage`.** A rejected job stays rejected
  across re-imports; tracking a job is one atomic action.
- **DB-driven source registry** (add a company by INSERT, not code change).
- **Two-level staging** (raw fetch → normalized) for crash-safe imports.
- **Staleness-expiry safety guard** (a source that errors or returns almost nothing is excluded
  from expiry, so an outage can't wipe the board).
- **Workday `og:description` HTML fallback** — recovers full descriptions Workday's API withholds.

### Discard / defer
- **Big-tech TLS-gated scrapers** (Microsoft/Apple/Tesla/Meta). Need TLS-fingerprint spoofing.
  Deferred behind an explicit decision (§7.4).
- **Paid keyword APIs** (Adzuna/USAJOBS). Need registered/paid keys; conflict with the spending
  rule. Skip unless free-source yield proves insufficient.
- **iCIMS / Oracle Recruiting Cloud.** No repo solved these. Known gap, not a target.

---

## 3. Tech stack & architecture

### 3.1 Stack (chosen by the user)

| Layer | Choice | Notes |
|---|---|---|
| Frontend | **Angular** (latest LTS, standalone components, signals) | SPA. TypeScript. Talks to Flask over JSON. |
| UI styling | Tailwind CSS + a small custom design system (§6) | Claude/Anthropic-like aesthetic. |
| Backend | **Python 3.12+ / Flask** (app factory, blueprints) | JSON REST API. `uv` for deps. |
| API structure | Flask blueprints per domain + marshmallow/pydantic schemas | Or Flask-Smorest for typed OpenAPI if wanted. |
| ORM | **SQLAlchemy 2.x + Alembic** (migrations) | Provider-agnostic. |
| DB (now) | **SQLite** (local file) | Zero-config; user hosts locally. |
| DB (later) | **AWS RDS — PostgreSQL (psycopg)** | SQLAlchemy URL swap; design schema portably. |
| Hosting (later) | **AWS EC2** | Gunicorn behind Nginx, or containerized. |
| AI | **Anthropic Python SDK** (`anthropic`) | Official SDK; per-user BYO key. |
| Background work | **APScheduler** (in-process) now → **Celery/RQ + Redis** if it grows | Scheduled batches + long scrape/score runs (§7.17). |
| Auth | **Flask-JWT-Extended** (+ passlib/argon2 hashing) | Email+password now; OAuth later if wanted. |
| Secrets | **`cryptography` Fernet** (local, key from env/keyring) → **AWS KMS/Secrets Manager** (prod) | For encrypting user API keys. |
| Scraping | **`requests` / `httpx`** for plain sources; **`curl_cffi`** for TLS-gated; **Playwright (Python)** if a headless browser is ever needed | Reuse `job-scraper-main` directly. |

> **Design rule:** keep the schema and data access **provider-agnostic** so SQLite → Postgres is a
> URL + driver swap. Avoid SQLite-only SQL. Use Alembic migrations from day one.

### 3.2 Project layout

```
jae/                     # git repo root
  pyproject.toml                # uv-managed deps
  src/jae/
    __init__.py                 # Flask app factory (create_app)
    config.py                   # env-driven config (DB URL, keys, cadences)
    extensions.py               # db (SQLAlchemy), jwt, scheduler singletons
    api/                        # blueprints: auth, jobs, applications, sources,
                                #   scoring, materials, networking, notifications, email, settings
    core/                       # domain models (SQLAlchemy) + enums + service interfaces
    scraping/                   # source adapters (port/reuse job-scraper-main) + registry + dedup + enrich
    scoring/                    # deterministic scorer + AI scorer + config
    ai/                         # Anthropic client, prompt templates, tailoring/drafting
    notifications/             # INotifier + Slack/Telegram/WhatsApp/email
    email_intake/              # inbound parse + classify + auto-status
    scheduler/                  # APScheduler jobs: intraday watch, full batches, email poll
  migrations/                   # Alembic
  client/                       # Angular app
  tests/                        # pytest
  docs/
  JAE_BUILD_PLAN.md      # this file
```

### 3.3 Request/data flow (high level)

```
Angular SPA ──JWT──> Flask JSON API ──> SQLAlchemy ──> SQLite/Postgres
                          │
                          ├─> Scraping engine (background) ──> external ATS APIs (requests/curl_cffi)
                          ├─> Deterministic scorer (in-process, free)
                          ├─> Anthropic SDK (gated, paid) — AI scorer / tailoring / drafting
                          ├─> APScheduler ──> intraday watch + 07:00/19:00 full batches + email poll
                          └─> LinkedIn graph (from user CSV import, in-DB)
```

### 3.4 Scraping: reuse job-scraper-main directly (the payoff of going Python)

Choosing Python **collapses the old build-vs-port dilemma**: `job-scraper-main` is already proven
Python, so its scrapers are **lifted in directly** rather than reimplemented.

- **Plain-HTTP sources** (Greenhouse, Lever, Ashby, Gem, SmartRecruiters, **Workday CxS**,
  Eightfold, Phenom, VC boards, Amazon, Google) port as-is behind JAE's adapter interface.
- **The 4 TLS-gated big-tech scrapers** (Microsoft/Apple/Tesla/Meta) that .NET *couldn't* reach
  become tractable via **`curl_cffi`** (browser TLS-fingerprint impersonation) — a native Python
  library. No sidecar, no second runtime.
- **Playwright (Python)** remains a fallback for anything that needs a real headless browser.

> **Net:** one stack, and *more* source reach than the .NET plan (big-tech moves from "deferred"
> to "feasible"). Still gate big-tech behind a `curl_cffi` dependency decision (§14) since it may
> also need a residential IP/proxy — but the code path is now straightforward.

---

## 4. Core product concepts (the model that makes it feel smooth)

These four ideas are the antidote to the old system's rigidity. Design them into the schema on
day one.

### 4.1 Few stages, many tags
The pipeline is a **short, stable, per-user-configurable stage list** — default
`New → Applied → Interview → Offer → Closed` (Closed sub-typed: Rejected / Declined / Withdrawn /
Ghosted). All granularity ("phone screen", "technical", "onsite", "take-home", "recruiter call")
lives in **free-form tags**, not in the stage enum. This is what lets one machine fit SWE, PM, and
finance simultaneously, and it's the direct fix for the user's "add a note like 'phone screen'"
request.

### 4.2 Triage inbox separate from active pipeline
- `Job.ReviewStatus` = `New | Tracked | Rejected` — triage state on the *job*.
- The **application/pipeline `Stage`** lives on the *application*, created when a job is tracked.
- `Rejected` **persists across re-imports** (a dismissed job never re-surfaces), with a reversible
  escape hatch.

### 4.3 Never block, always reversible
Any transition is allowed; off-map ones show a gentle warning, never an error. Track/untrack,
reject/un-reject, and stage moves are all reversible from anywhere.

### 4.4 Context-sensitive action panels
Each stage renders **only the relevant next actions** (not a giant dropdown). The UI guides with
recommended actions but never traps.

### 4.5 Multi-user & multi-role from the schema up
Every ownership-bearing row carries `UserId`. A first-class `RoleType` dimension
(e.g. `swe_intern`, `pm_intern`, `finance_intern`, `swe_newgrad`, …) drives per-user, per-role
scoring config, stages, and filters. **Retrofitting this later means migrating every table — so it
goes in on day one.**

---

## 5. Data model (schema)

> SQLAlchemy 2.x models (declarative), Alembic migrations. Names are entities; columns are
> illustrative. All timestamps UTC. Every user-owned entity has `user_id`. Design portably (SQLite
> now, Postgres later).

### 5.1 Identity & settings
- **User** — Id, Email, PasswordHash (argon2 via passlib), DisplayName, CreatedAt.
- **UserSettings** — UserId, AnthropicApiKeyEncrypted, DefaultModelForScoring,
  DefaultModelForDrafting, Timezone, (feature flags).
- **CandidateProfile** — UserId, structured resume (see §5.6) + free-text **Facts** the AI should
  use ("I'm authorized to work in the US", "I prefer backend", etc.).
- **WritingSample** — UserId, Kind (`cover_letter` | `outreach` | `bio`), Title, Body. The
  few-shot corpus for voice-matched drafting.

### 5.2 Roles & scoring config
- **RoleType** — UserId, Key, DisplayName, IsActive.
- **ScoringProfile** — UserId, RoleTypeId, AiThreshold (min deterministic score to reach AI),
  ModelOverride. One per (user, role).
- **ScoringDimension** — ScoringProfileId, Key (e.g. `skills_match`, `seniority_fit`,
  `location`, `comp`, `recency`, `company_fit`, `source_quality`, `role_match`,
  `application_friction`), Weight (0–100), **IntentText** (the user's own "what matters to me for
  this dimension", YAML-profile-style), Config (JSON — e.g. include/exclude keyword lists,
  preferred locations).

### 5.3 Sources & imports (registry-driven)
- **JobSource** — UserId (or global), Key, SourceType (`greenhouse|lever|ashby|workday|
  smartrecruiters|eightfold|phenom|gem|vc_board|direct|github_readme|rss|muse|remotive|remoteok|
  hn`), Config (JSON — e.g. Workday `{tenant, dc, site}`; a slug; a URL), IsActive, LastRunAt,
  LastStatus, Notes.
- **ImportRun** — Id, StartedAt, FinishedAt, TriggeredBy, Status, per-source rows:
- **ImportRunSource** — ImportRunId, JobSourceId, Fetched, Added, Duplicates, Errors, DurationMs,
  ErrorDetail. (Backs the Data Sources page and the staleness guard.)

### 5.4 Jobs
- **Job** — Id, UserId, DedupHash, Company, Title, Location, Description, Requirements (JSON),
  Compensation, ApplyUrl, SourceKey, SourceJobId, DatePosted, DiscoveredAt, UpdatedAt,
  **ReviewStatus** (`New|Tracked|Rejected`), DeterministicScore, DeterministicBreakdown (JSON),
  AiScore, AiExplanation, AiStrengths (JSON), AiConcerns (JSON), AiFlags (JSON),
  ScoredAt, RoleTypeId (inferred/assigned).
- **RawJob** (two-level staging) — Id, ImportRunId, SourceKey, Payload (JSON), Processed. Fetch
  writes here first; a normalizer turns rows into `Job`s (crash-safe).

### 5.5 Applications (pipeline)
- **Application** — Id, UserId, JobId, Stage (FK to configurable Stage), CreatedAt, UpdatedAt,
  NextFollowUpDate (cache).
- **Stage** — UserId, Key, DisplayName, Order, Group (`open|interview|offer|closed`),
  ClosedReason (nullable). Configurable per user.
- **StateTransition** — Id, ApplicationId, FromStage, ToStage, TransitionedAt, Notes. (Full audit
  history — carried from Vialis.)
- **Tag** — UserId, Name, Color. **ApplicationTag** — ApplicationId, TagId. (Relational, so tags
  are queryable: "all apps with a pending onsite".)
- **FollowUp** — Id, ApplicationId, Type (`thank_you|check_in|withdrawal|custom`), Label, DueDate,
  Status (`pending|done|dismissed`), Source (`rule|manual`), DraftBody (nullable), ResolvedAt.
- **FollowUpRule** — UserId, RoleTypeId (nullable), TriggerStage, Type, OffsetDays. (Configurable
  seeding — generalizes Vialis's hardcoded rules.)

### 5.6 Application materials
- **ResumeItem / ResumeBullet** — structured base resume (Kind, Title, Org, Date, bullets each
  with `DemonstratesTags`). The tailoring engine selects/orders/rephrases these; never fabricates.
- **PreparedMaterial** — ApplicationId, Kind (`tailored_resume|cover_letter|qa`), Content (JSON),
  Model, PromptVersion, GeneratedAt, UserEdited (bool).

### 5.7 Networking (LinkedIn)
- **Contact** — UserId, FullName, CurrentCompany, CurrentTitle, RelationshipDegree
  (`first|second|alumni|manual`), ConnectionStrength, Source (`linkedin_csv|manual`), LinkedInUrl,
  Email (nullable), Notes, LastInteractionAt.
- **ContactImport** — UserId, ImportedAt, RowCount, Source. (Audit of CSV imports.)
- **OutreachDraft** — ContactId, JobId (nullable), Channel (`linkedin|email`), Body, GeneratedAt,
  UserEdited.

### 5.8 Learning loop
- **FeedbackEvent** — UserId, JobId, EventType (`tracked|rejected|note`), Categories (JSON),
  Note, CreatedAt.
- **PreferenceSummary** — UserId, RoleTypeId, ThemesJson, CalibrationNote, CalibrationApproved,
  BasedOnCount, Model, GeneratedAt. (Theme synthesis + outcome calibration, per role.)

### 5.9 Favorites, watches, notifications & scheduling
- **FavoriteCompany** — UserId, Company (name) and/or JobSourceId, AddedAt. Companies the user
  most cares about; the intraday light watch (§7.17) scrapes these preferentially.
- **WatchRule** — UserId, Name, TitleKeywords (JSON list — "WORD 1" set, e.g.
  `["intern","internship","co-op"]`), DescriptionKeywords (JSON list — "WORD 2" set, e.g.
  `["software","swe","software engineering"]`), Scope (`favorites | all`), MinTitle/DescMatch
  (all-of vs any-of), ChannelIds (which notifiers to fire), IsActive. **Pure string match — no AI.**
- **NotificationChannel** — UserId, Type (`slack | telegram | whatsapp | email`), Config (JSON:
  webhook URL / bot token + chat id / phone), IsActive, VerifiedAt.
- **NotificationLog** — UserId, ChannelId, Kind, RefId (job/application/email), Payload, SentAt,
  Status. Also the **dedup ledger** — a given job never pings the same channel twice.
- **ScheduledTask** — UserId, Kind (`intraday_watch | full_batch_am | full_batch_pm | email_poll`),
  CronExpression, IsEnabled, LastRunAt, LastStatus.

### 5.10 Email intake & auto-status
- **InboundEmailConfig** — UserId, Address (the dedicated address, e.g. `everett+jobs@…`),
  Provider (`ses | mailgun | sendgrid | imap`), Config (JSON), IsActive.
- **EmailMessage** — Id, UserId, From, FromDomain, Subject, BodyText, ReceivedAt,
  MatchedApplicationId (nullable), Classification (JSON: `type` ∈
  `{acknowledgment, interview_invite, rejection, offer, request_info, other}`, `importance` ∈
  `{low, medium, high}`, `confidence` 0–1, `summary`), ActionProposed, ActionTaken, UserConfirmed,
  IsArchived.

### 5.11 Background spend budget
- **BudgetSettings** — UserId, MonthlyBackgroundBudgetUsd, AlertThresholdPct, HardStop (bool).
- **SpendLog** — UserId, Source (`scheduled_scoring | email_classify | drafting | …`),
  EstimatedUsd, Model, Tokens, CreatedAt. Powers a per-user spend dashboard and the background-AI
  cap (§7.17).

---

## 6. UI / design system — "Claude-website" aesthetic

> **⚠ Superseded (2026-07-15).** After visual comparison rounds, the direction pivoted to
> **"Ink & Iris" — dark-first**: blue-black surfaces, violet accent, with **Newsreader**
> headings + **Inter** body + **JetBrains Mono** numerals. The authoritative tokens live in
> `docs/superpowers/specs/2026-07-15-phase0-foundation-design.md` §3. The cream/terracotta
> values below are kept for history only; everything else in this section (component library,
> key screens, spacing) still applies — **except pill/capsule shapes: the 999px radius was
> dropped on review and is never used. Tags/badges take the 8px control radius.**

The target feel: **warm, editorial, calm, confident.** Anthropic's site vibe — cream paper
backgrounds, a clay/terracotta accent, a serif display face for headings paired with a clean sans
for body, generous whitespace, soft borders, restrained motion.

### 6.1 Design tokens (starting point — refine with the user)

```
Color
  --bg            #F7F4EE   (warm paper / cream)
  --surface       #FFFFFF
  --surface-alt   #F0EBE1
  --border        #E4DCCF
  --text          #1F1B16   (near-black warm)
  --muted         #6B6459
  --accent        #CC785C   (Claude clay / terracotta)
  --accent-hover  #B5654C
  --accent-soft   #F3E3DB
  --success       #4F7A5B
  --warning       #C08A3E
  --danger        #B4544A

Type
  Display/headings: a warm serif (e.g. "Tiempos", "Source Serif 4", "Newsreader")
  Body/UI:          a clean grotesque sans (e.g. "Inter", "Söhne"-like)
  Mono:             "Berkeley Mono"-like / "JetBrains Mono"

Shape & space
  --radius        12px (cards), 8px (controls), 999px (pills)
  Spacing scale   4 / 8 / 12 / 16 / 24 / 32 / 48
  Shadow          subtle, low-opacity, warm-tinted
  Motion          150–200ms ease; reduce-motion respected
```

### 6.2 Component library (build once, reuse)
Buttons (primary/ghost/danger), Cards, Tags (with color; rounded-rectangle, never
pill/capsule-shaped), Score badge, Stat tile, Data
table with expandable rows, Slider + intent-text control (for scoring), Toggle, Modal/confirm
dialog, Toast, Empty state, Skeleton loader, Kanban column + card, Tag input, Diff viewer (for
resume tailoring), Cost-confirm dialog (reusable spend gate).

### 6.3 Key screens (each needs a UX-question pass before building — §12)
1. **Onboarding / auth** — sign up, sign in, first-run setup wizard.
2. **Dashboard / home** — pipeline snapshot, what-needs-attention, quick actions.
3. **Job inbox (triage)** — fast keyboard-driven review; Track / Reject / open; optimistic UI.
4. **Job detail** — full posting, deterministic breakdown, AI score + explanation, Track button.
5. **Pipeline (Kanban + list toggle)** — stages as columns, tags on cards, drag or click to move.
6. **Application detail** — stage + tags + notes, transition history, follow-ups, materials.
7. **Scoring settings** — sliders + per-dimension intent text + live re-rank preview + AI threshold.
8. **Data Sources** — health badges, per-source yield, run triggers, recent runs, staleness warnings.
9. **Discovery run** — configure + confirm cost + background progress.
10. **Networking / connections** — import CSV, browse contacts, per-company connection finder, outreach drafts.
11. **Materials** — base resume editor, tailored-resume review (diff), cover-letter drafter.
12. **Settings** — API key, profile facts, writing samples, role types, stages, tags, follow-up rules.
13. **Learning / insights** — feedback themes, calibration note (with Activate), funnel stats.

---

## 7. Feature specifications

Each feature below is a spec. The building session should turn each into (a) a UX-question pass,
(b) API endpoints, (c) Angular screens, (d) tests.

### 7.1 Auth & accounts
- Flask-JWT-Extended, email + password (argon2 hashing), JWT access + refresh tokens.
- Angular auth guard + interceptor (attach JWT, refresh on 401).
- First-run wizard: create account → enter Anthropic key → pick role type(s) → import resume →
  (optional) import LinkedIn CSV → done.
- **Design note:** locally single-user, but multi-user-ready. Don't shortcut `UserId` scoping.
- *Future:* OAuth (Google) sign-in; email verification; password reset.

### 7.2 Settings: profile, facts, writing samples, API key
- **API key:** entered in Settings, **encrypted at rest** (`cryptography` Fernet → KMS in prod),
  never returned to the client in plaintext (show `sk-…last4`). Validate with a cheap test call
  (behind a confirm).
- **Facts:** free-text the AI always gets as context (work authorization, preferences, constraints).
- **Writing samples:** the user pastes 2–3 real cover letters / outreach messages. These are the
  few-shot voice corpus. **This is the gating input for good cover letters** — without them,
  drafting produces generic slop (a known failure mode). The UI should actively prompt for them.
- **Base resume editor:** structured (sections → items → bullets with tags).

### 7.3 Discovery engine — sources
Adapter interface (mirror Vialis's clean ABC): `Task<IReadOnlyList<RawJob>> FetchAsync(JobSource
source, FetchOptions opts)` — **never throws**, returns partial results, logs failures.

**Tier 1 — standard ATS (keyless JSON, full descriptions):** Greenhouse, Lever, Ashby, Gem,
SmartRecruiters.
**Tier 2 — gated enterprise (browser UA / CSRF):** **Workday CxS** (Appendix A), Eightfold, Phenom.
**Tier 3 — VC boards:** a16z, Sequoia (Consider CSRF), YC/WAAS (discovery-only).
**Tier 4 — direct big-tech:** Amazon, Google (plain HTTP, verified). *Deferred:* MS/Apple/Tesla/Meta.
**Tier 5 — aggregators/fallbacks:** The Muse, Remotive, RemoteOK, HN Who's Hiring, SimplifyJobs/
Zapply GitHub readmes.

Shared plumbing: centralized browser User-Agent (env-overridable); per-source-type concurrency
cap inside a bounded parallel runner; auto-discovery of a company's ATS from an apply URL;
per-source `MaxPages` caps; relative-date → absolute-date normalization; **`og:description`
fallback** to recover Workday descriptions.

### 7.4 The big-tech / TLS-gating decision (deferred)
Microsoft/Apple/Tesla/Meta block datacenter IPs via TLS fingerprinting / WAFs. **On Python this is
tractable:** `curl_cffi` impersonates a real browser's TLS ClientHello (JA3/JA4). **Options:** add
`curl_cffi` (small dependency), or Playwright (Python) headless, or skip. **Recommendation:** ship
the plain-HTTP majority (incl. Workday) first, then enable big-tech via `curl_cffi` — noting it may
still need a residential IP/proxy to fully succeed. **Everett's call (§14).**

### 7.5 Dedup & enrichment
- **Dedup (port Vialis's 3-gate design exactly):** exact hash first, then fuzzy = company
  similarity ≥ threshold **AND** title token-overlap ≥ threshold **AND** description overlap ≥
  threshold. Keep the more complete row; merge metadata. Cross-run seen-set so re-imports don't
  duplicate.
- **Enrichment:** when a thin stub's apply URL is a known ATS job, fetch the real body before
  scoring (incl. Workday `og:description`).
- **Display dedup (from Job-Hunter-Pro):** collapse same company+title across cities in the list
  view with a "N locations" badge.

### 7.6 Two-stage scoring (a headline feature — get this right)

**Stage 1 — Deterministic (free, in-process, always runs).**
A weighted sum across configurable **dimensions**. For each dimension the user sets a **weight
slider (0–100)** *and* writes **intent text** ("what matters to me here") plus optional structured
config (keyword include/exclude, preferred locations, comp floor). Default dimensions:

| Dimension | What it measures |
|---|---|
| `role_match` | Does the title/description match the target role type? |
| `seniority_fit` | Intern/new-grad vs. senior/experience-required (exclusion list). |
| `skills_match` | Overlap with the user's skills / include keywords; penalize exclude keywords. |
| `location` | Preferred / acceptable / remote handling. |
| `comp` | Meets/exceeds comp expectations (when present). |
| `company_fit` | Stage / size / industry preferences; avoid-industry penalty. |
| `recency` | How recently posted. |
| `source_quality` | Full-description sources rank above headline stubs. |
| `application_friction` | Quick-apply vs. long form (when detectable). |

Output: **0–100 deterministic score** + a transparent per-dimension breakdown (shown in the UI).

**Threshold gate.** Only jobs scoring **≥ AiThreshold** (per-role, user-set) proceed to Stage 2.
This is the spend-control lever — and it's fully in the user's hands.

**Stage 2 — AI (paid, Claude, gated).**
For the top slice only: send full profile + facts + job description to Claude → structured
`{score, explanation, strengths[], concerns[], flags[]}`. Same system/user prompt-injection
boundary as before (user data trusted in system turn; scraped posting in user turn). Haiku by
default; user-overridable. **Always behind a cost-estimated confirm.**

**Scoring Settings screen (the Job-Hunter-Pro pattern, improved):**
- Sliders for each dimension weight, each with its **intent-text** field.
- The AI threshold slider, with a live count: "≈ N of your current jobs would reach AI scoring
  (est. $X)."
- **Live re-rank preview:** as sliders move, the current job list re-sorts by the new deterministic
  score *without* any AI call (free, instant).
- Per-role-type profiles (SWE vs. PM have different weights & intent).

### 7.7 Job inbox (triage)
Fast, keyboard-first review of `New` jobs. Each row: company, title, location, deterministic score
(color badge), AI score if present. Actions: **Track** (→ creates Application at first stage,
optimistic remove), **Reject** (persists), **open detail**. Filters by role type, score, source,
tag. Bulk actions. Empty state invites a discovery run.

### 7.8 Pipeline (applications)
- **Kanban** (stages as columns) + **list** toggle. Cards show company/title, tags, next follow-up,
  days-in-stage.
- Move a card → transition (logged with optional note); off-map moves warn, never block.
- **Tags** on cards (add "phone screen", "onsite", etc. inline). Filter the board by tag.
- Application detail: stage + tags + notes, full transition history, follow-ups, prepared
  materials, the linked job posting, and networking (connections at this company).

### 7.9 Follow-ups & drafting
- Rule-seeded on stage entry (configurable `FollowUpRule` per role/stage), plus manual adds.
- **Batch draft** due follow-ups behind one cost confirm (Haiku). Each draft grounded in the
  application's context (stage history, job excerpt, the user's tracking note, writing samples).
- Review-edit-send; never auto-send.

### 7.10 Application materials
- **Resume tailoring:** select/reorder/ground-rephrase base resume items to a role; anti-fabrication
  enforced in code (every tailored bullet must trace to a real one); shown as a **diff**.
- **Cover-letter drafter:** voice-matched using the user's **writing samples** as few-shot; grounds
  specifics in the job posting; shown for review. (Blocked on the user providing samples — the UI
  should make that the prerequisite step.)
- **Application Q&A:** drafts for common questions ("Why this role?").
- *Later:* PDF export (e.g. WeasyPrint / ReportLab).

### 7.11 Networking / LinkedIn connection finder

> **Reality check (a "bad call" guardrail).** LinkedIn's API does **not** expose your connection
> graph, and scraping LinkedIn violates their ToS and is actively litigated. **Second-degree
> connections are not programmatically obtainable.** So:

- **MVP (honest, allowed):** the user exports their LinkedIn connections (LinkedIn's official
  "Get a copy of your data" → `Connections.csv`: First/Last name, Company, Position, Connected-On,
  URL, sometimes email). We import that into `Contact` rows. Then, on any job/company, we surface
  **first-degree connections whose Company matches** (and flag school-alumni if the user adds that
  data). Claude drafts warm outreach grounded in the relationship.
- **Second-degree "finder":** cannot be fetched from LinkedIn. Offer two realistic paths: (a)
  **manual entry** ("my contact Maria knows someone at Stripe"), and (b) a *future* option where a
  first-degree contact shares *their* export. **Design the graph to support 2nd-degree edges, but
  populate them manually — don't promise automated 2nd-degree discovery.**
- **Outreach drafting:** warm (1st-degree) vs. cold-but-affiliated (alumni) get different tones.
  Never sends anything.
- *Optional future:* official **LinkedIn OAuth** only gives basic profile — not connections — so
  it doesn't unlock the finder. Note but don't build on it.

### 7.12 Data Sources page
Per-source health (OK / Stale / Never-run), fetch-method badge, last-run yield (fetched / new /
dupes / errors), 7-day trend, expandable per-company sub-rows, an **AI-scoring coverage bar**, a
recent-runs table with expandable errors, and **run triggers** (full import / score-only) with
>24h staleness warnings. Backed by `ImportRun` / `ImportRunSource`. Includes the **staleness guard:
a source that errored or returned almost nothing is excluded from expiry** so an outage can't wipe
the board.

### 7.13 Learning loop
- **Feedback aggregation:** track/reject events + categories + notes → per-role preference profile.
- **Theme synthesis:** periodically (bounded cost, gated) synthesize the user's notes into themes
  that feed scoring context.
- **Outcome calibration:** join application outcomes (reached interview vs. died) back to the AI's
  own assessments; synthesize a calibration note (**saved as a draft; user activates it** — never
  auto-applied). Per role type.

### 7.14 Interview prep (from the original vision — later phase)
When an application enters an interview stage: compile a company/role research briefing (web
search + synthesis), likely questions (technical + behavioral with STAR drafts), and questions to
ask. Surface any network contacts who've interviewed there. Reference material, not scripts.

### 7.15 Favorites & keyword watch → push notifications

**Goal:** the user marks companies as **favorites** and defines **watch rules**; when a favorited
company posts a matching role, they get an instant push (Slack / Telegram / WhatsApp) — **with no
AI cost**, on a tight intraday cadence.

- **Favorites:** star a company anywhere (job/company view). Stored in `FavoriteCompany`.
- **Watch rule (the "WORD 1 / WORD 2" filter):** title contains any of a **WORD-1 set**
  (e.g. `Intern`, `Internship`, `Co-op`) **AND** description contains any of a **WORD-2 set**
  (e.g. `Software`, `SWE`, `Software Engineering`). All keyword matching is **plain, case-
  insensitive string match — deliberately no AI**, so it's free and runs every couple of hours.
  Multiple rules per user; each can target favorites-only or all sources and choose which channels
  to notify.
- **"Posted within this window" is defined operationally as newly-discovered.** Because posting
  dates are unreliable (Workday gives only relative text), the trigger is **"a job that wasn't in
  the prior seen-set and matches the rule."** This is robust and is exactly what the user means by
  "posted since the last check."
- **Notification payload:** company, title, location, apply link, which rule matched, deterministic
  score if available. The `NotificationLog` dedup ledger guarantees one ping per job per channel.
- **Notifier abstraction (`INotifier`):**
  - **Slack** — incoming webhook (or bot token). *Easiest; recommended MVP.*
  - **Telegram** — bot API + chat id. *Also trivial and free; great fallback/alternative.*
  - **WhatsApp** — requires a BSP (Twilio) or Meta Cloud API + business approval. *Heaviest —
    defer unless specifically wanted.*
  - **Email** — reuse the outbound mailer.
- **UX:** a "Notifications" settings screen to connect a channel (paste a Slack webhook / Telegram
  token), send a **test ping**, and manage watch rules with a live "N current jobs would match"
  preview.

### 7.16 Email intake & auto-status ("if I get denied, it denies me")

**Goal:** a **dedicated inbound email address** the user gives employers (or forwards to). JAE
reads incoming mail, flags anything even moderately important, and — for clear rejections — updates
the matching application automatically.

- **Inbound transport (pick one; SES fits the AWS plan):**
  - **AWS SES inbound** — MX → SES receipt rule → S3 + SNS/Lambda → POST to our API. Native on
    EC2/AWS. *Recommended for prod.*
  - **Mailgun / SendGrid Inbound Parse** — provider POSTs parsed email to a webhook. Easiest to
    start, no infra.
  - **IMAP polling** (`imap-tools` / stdlib `imaplib`) of a Gmail/mailbox — simplest locally; the
    `email_poll` scheduled task pulls new messages.
- **Pipeline per message:** receive → parse (from, domain, subject, body) → **match to an
  application** (by company domain / thread / known recruiter address) → **AI-classify** (cheap
  model, e.g. Haiku): `{type, importance, confidence, one-line summary}`.
- **Actions:**
  - **Rejection, high confidence, single matched app** → auto-transition that application to
    **Closed/Rejected** (logged, **reversible**, and the user is notified). This is the "deny me"
    behavior.
  - **Interview invite / offer / request-for-info / important** → **flag + notify**, and *propose*
    the stage change for one-tap confirm (don't silently move forward — see guardrail).
  - **Low confidence or no matched app** → land in an **Email inbox** for quick triage with a
    proposed action.
- **⚠ Guardrail (a real bad-call risk):** silent auto-deny can mis-close an *active* application —
  e.g. a rejection for role A at a company where you're interviewing for role B, or an ambiguous
  "this role is filled, but we'd love to stay in touch." So the rule is: **auto-apply only
  high-confidence rejections that match exactly one open application**, always reversible and
  notified; everything else is *proposed*, not applied. Never lose an active app to a misread email.
- **Importance flagging:** the classifier's `importance` drives notifications — `high`/`medium`
  ping the user; `low` just files quietly. "Even moderately important" = the `medium` threshold.

### 7.17 Scheduling & two-tier batch architecture

The engine runs on two cadences with very different cost profiles:

| Tier | Cadence (default, configurable) | Scope | AI? | Notifies? |
|---|---|---|---|---|
| **A — Intraday light watch** | every ~2 hours | favorited companies' sources | **No AI** — keyword match only | Slack/Telegram/WhatsApp on a WORD-1+WORD-2 match |
| **B — Full batch** | **07:00 and 19:00** local | **all** sources | **Yes** — full deterministic + AI scoring | Morning/evening digest |

- **Tier A** is cheap and frequent: scrape the favorites subset → dedup against the seen-set →
  apply watch rules → push on newly-discovered matches. No pipeline writes beyond new `Job` rows;
  no paid calls. This is what gives near-real-time "your favorite just posted a SWE internship" pings.
- **Tier B** is the "greater batching": full discovery across every source → dedup → enrich →
  deterministic score → **AI score the above-threshold slice** → learning updates → a
  **digest notification** ("morning batch: 14 new, 3 scored ≥ 80, 1 at a favorite"). Twice daily.
- **Implementation:** **APScheduler** (in-process, cron triggers) to start; graduate to
  **Celery/RQ + Redis** if runs get heavy or need to survive restarts. Cron expressions live in
  `ScheduledTask` so the user can change cadence/times from Settings. On EC2 an in-process scheduler
  under Gunicorn is fine (pin to one worker or use a dedicated scheduler process); a systemd timer
  is the fallback. Each run writes an `ImportRun` (visible on the Data Sources page).
- **Background spend budget (reconciling automation with "ask before spending"):** scheduled AI
  (Tier B scoring, email classification) can't ask per-call, so the user sets a **monthly
  background-AI budget** (`BudgetSettings`) with alerts and an optional hard stop. Background AI
  draws from it and logs to `SpendLog`; if the cap is hit, work **queues unscored/unclassified and
  flags** rather than overspending. **Interactive** actions (manual discovery, tailoring, drafting)
  still use the per-call confirm gate. A **spend dashboard** shows month-to-date by source. *(This
  is a deliberate evolution of the spending rule for background work — see §14 to confirm.)*
- **Quiet hours & rate:** per-user quiet hours suppress non-critical pings; a max-notifications-per-
  run cap prevents a burst (e.g. 40 new roles) from spamming the channel — collapse into a single
  summary above a threshold.

---

## 8. Integrations

| Integration | Now | Later | Notes |
|---|---|---|---|
| **Anthropic API** | Yes (official `anthropic` Python SDK) | — | Models: Opus 4.8 `claude-opus-4-8`, Sonnet 4.6 `claude-sonnet-4-6`, Haiku 4.5 `claude-haiku-4-5-20251001`. Haiku for scoring/drafting; Sonnet for tailoring/cover letters. Per-user BYO key. |
| **ATS sources** | Python adapters (reuse job-scraper-main) | Big-tech via `curl_cffi` | §7.3–7.4 |
| **LinkedIn** | CSV import (official export) | — (no connection API exists) | §7.11 — do not scrape. |
| **Web search** (interview prep) | — | Yes | Provider TBD (Brave/Bing API, or Anthropic web tools). |
| **Inbound email** (auto-status) | Yes (IMAP/Mailgun to start) | AWS SES inbound | §7.16. Dedicated address → classify → flag/auto-status. |
| **Slack** (notifications) | Yes (incoming webhook) | Bot app | §7.15. Easiest push channel; MVP. |
| **Telegram** (notifications) | Yes (bot API) | — | Free, trivial; good WhatsApp alternative. |
| **WhatsApp** (notifications) | — | Twilio / Meta Cloud API | Needs BSP + business approval; defer. |
| **Scheduler** (batches) | Yes (APScheduler) | Celery/RQ + Redis | §7.17. Intraday watch + 2×-daily full batch. |
| **Calendar** (interview times) | — | Maybe | Deferred; privacy + complexity. Manual for now. |
| **AWS** | Local SQLite | EC2 + RDS Postgres + KMS/Secrets Manager + SES | Provider-agnostic SQLAlchemy from day one. |

---

## 9. Security & privacy

- **API keys** encrypted at rest; never sent back to client in plaintext; validated via a gated
  test call. In prod, keys live in KMS/Secrets Manager, not the DB.
- **Auth:** hashed passwords (argon2), JWT with short-lived access + refresh, HTTPS only,
  secure/httpOnly refresh cookie or secure storage.
- **Prompt-injection boundary:** scraped/untrusted text always goes in the *user* turn; trusted
  user/config data in the *system* turn. Never let a job posting's text act as instructions.
- **Per-user data isolation:** every query scoped by `UserId`; verify ownership on every mutation.
- **PII:** LinkedIn contacts and writing samples are sensitive — encrypt-at-rest option, clear
  delete/export controls, never shared cross-user.
- **Scraping etiquette:** respect robots/ToS, browser UA, rate caps, backoff; no LinkedIn scraping.
- **Notification tokens & webhooks** (Slack/Telegram/Twilio) are secrets — encrypted at rest,
  never returned to the client, verified with a test ping on save.
- **Inbound email** is untrusted content: classify it in the *user* turn (prompt-injection
  boundary), sanitize before display, and never let email body text trigger actions except through
  the classified-and-gated pipeline (§7.16). Auto-status changes are always reversible + audited.
- **Background budget** enforced server-side (`BudgetSettings` hard stop) so a runaway schedule
  can't overspend a user's key.

---

## 10. Non-functional requirements

- **Performance:** deterministic scoring + re-rank preview must feel instant (in-process). Scrape/
  AI runs are background jobs with progress.
- **Reliability:** adapters never crash the run; two-level staging for crash-safe imports;
  staleness guard; partial results always saved.
- **Cost:** every paid call estimated + confirmed; two-stage scoring bounds AI spend; a per-user
  running spend view.
- **Accessibility:** keyboard-first triage; focus states; reduced-motion; color-contrast on the
  warm palette.
- **Portability:** SQLite ↔ Postgres via SQLAlchemy; no provider-specific SQL.
- **Observability:** structured logging; per-run audit; an internal health page.

---

## 11. Testing strategy

- **Unit:** scorer (deterministic math + threshold), dedup gates, adapter parsers (against saved
  fixture payloads — no live calls), anti-fabrication grounding, tag/stage logic.
- **Integration:** pytest with a SQLite test DB (SQLAlchemy); Flask test client for endpoints;
  auth flows.
- **Adapter fixtures:** save real JSON payloads per source; parse-test offline (live network only
  in a manual, opt-in suite — never in CI, never auto-spend).
- **AI calls:** fake the Anthropic client in tests; a tiny opt-in live suite for prompt quality,
  gated on a real key + explicit flag.
- **E2E (later):** Playwright against the Angular app for the core flows.

---

## 12. UX-first development protocol (a working agreement for the building session)

> The user's explicit ask: *the app must ask extensive questions about user feel and flow when
> doing anything.* Encode this as the way the session works.

**Before implementing any screen or flow, the session must present options and ask about:**

1. **Entry:** How does the user get here? What did they just do?
2. **Primary action:** What's the one thing this screen is for? Make it obvious.
3. **Layout:** Propose 1–2 concrete layouts (ASCII/mock) and let the user pick.
4. **Empty state:** What shows before there's data? What's the invitation?
5. **Loading:** Skeleton? Spinner? Optimistic?
6. **Error:** What can fail, and how is it shown without alarm?
7. **Success / next:** After the action, what happens and where do they land?
8. **Input:** Keyboard-first? Drag? Inline edit? Mobile behavior?
9. **Reversibility:** How does the user undo this?
10. **Cost:** Does this spend money? If so, the confirm gate.

**Cadence:** UX questions → agree on the flow → build API + component → show it → refine. Small
increments, reviewed. Don't batch-build many screens before showing one. (Matches the user's
pair-slowly, own-the-design working style.)

---

## 13. Development roadmap (ordered; each phase delivers value)

> Ordered so the app is usable early and each phase builds on a solid base. `UserId`, `RoleType`,
> configurable stages, and tags go in during Phase 1 — they're load-bearing.

### Phase 0 — Foundation & scaffolding
- Project structure (§3.2); Flask app factory + blueprints; Angular app shell; SQLAlchemy + SQLite;
  Alembic migrations; `uv` deps; CI; structured logging.
- Design system: tokens, base components (§6). **UX pass on the app shell / nav.**
- Health check endpoint; seed data.
- *Deliverable:* empty but styled app you can run locally, DB migrates.

### Phase 1 — Auth, settings, schema core
- Flask-JWT-Extended + argon2; Angular auth guard/interceptor; first-run wizard.
- Settings: encrypted API key, facts, writing samples, base resume editor.
- Full schema with `UserId` / `RoleType` / configurable `Stage` / `Tag` in place.
- *Deliverable:* a user can sign up, save their key + profile, configure role types & stages.

### Phase 2 — Discovery engine (the reach)
- Adapter interface + registry (`JobSource`) + two-level staging + `ImportRun`.
- Tier 1 ATS (Greenhouse/Lever/Ashby/Gem/SmartRecruiters) → then **Workday CxS** (+ og:desc) →
  Eightfold/Phenom → VC boards → Amazon/Google → aggregators.
- Dedup (3-gate) + enrichment + auto-discovery + concurrency caps.
- **Data Sources page** + background run + cost-free import.
- *Deliverable:* run a discovery and see real jobs, including gated-enterprise, with health
  visibility.

### Phase 3 — Two-stage scoring
- Deterministic scorer + dimension config + **Scoring Settings screen** (sliders + intent text +
  live re-rank preview + threshold).
- AI scorer (gated, Haiku) on the above-threshold slice; job detail shows breakdown + AI result.
- *Deliverable:* jobs ranked by a fully-customizable free score; AI only on the best, cost-gated.

### Phase 4 — Triage & pipeline
- Job inbox (keyboard-first, optimistic) with `ReviewStatus`.
- Kanban + list pipeline; stage moves (warn-not-block) with history; **tags & notes**; follow-ups
  (rules + manual) + batch drafting.
- *Deliverable:* the full discover → triage → track → move-through-stages loop, feeling smooth.

### Phase 5 — Notifications, favorites & scheduled batches
- Favorites + `WatchRule` (WORD-1/WORD-2 keyword filters, no AI). `INotifier` with **Slack** (and
  **Telegram**) channels + test ping. `NotificationLog` dedup + quiet hours + burst collapse.
- Scheduler (APScheduler): **Tier A intraday light watch** (every ~2h, favorites, keyword-
  only, pushes) + **Tier B full batch** (07:00 & 19:00, all sources, full + AI scoring, digest).
- **Background spend budget** (`BudgetSettings` + `SpendLog` + spend dashboard) so scheduled AI is
  capped, not per-call-confirmed.
- *Deliverable:* near-real-time pings when a favorite posts a matching role; automatic twice-daily
  full runs; the app works while you're not looking. *(Depends on Phase 2 discovery + Phase 4
  pipeline.)*

### Phase 6 — Email intake & auto-status
- Inbound address (IMAP/Mailgun to start → SES in prod), parse → match-to-application →
  AI-classify (cheap) → **auto-close high-confidence single-match rejections (reversible)**, flag/
  propose everything else, Email inbox for the rest. Importance-driven notifications.
- *Deliverable:* rejections update themselves; interviews/offers get flagged; nothing important
  slips by. *(Depends on Phase 4 applications + Phase 5 notifications.)*

### Phase 7 — Application materials
- Resume tailoring (diff, anti-fabrication) + cover-letter drafter (voice-matched) + Q&A.
- *Deliverable:* prepare a tailored package per application for review. *(Can be pulled earlier —
  ahead of Phases 5–6 — if materials matter more to you than automation; it's independent.)*

### Phase 8 — Networking
- LinkedIn CSV import → contacts graph → per-company connection finder (1st-degree + alumni) →
  outreach drafting. Manual 2nd-degree edges.
- *Deliverable:* "who do I know at company X" + drafted, review-only outreach.

### Phase 9 — Learning loop & insights
- Feedback aggregation, theme synthesis, outcome calibration (draft → activate), funnel insights.
- *Deliverable:* scoring that improves from real outcomes; an insights view.

### Phase 10 — Interview prep (stretch)
- Research briefing + question generation on interview-stage entry; network cross-ref.

### Phase 11 — Deploy & hardening
- EC2 deploy; RDS Postgres migration (provider swap + data migration); KMS for secrets; SES
  inbound wiring; monitoring; backups; big-tech scraper decision (§7.4) revisited.

---

## 14. Open decisions for Everett (confirm before/while building)

1. **Project name** — keep "JAE", revive "Vialis", or new? **✅ Decided 2026-07-15: JAE.**
2. **Reuse vs. rewrite scrapers** (§3.4) — lift `job-scraper-main`'s modules in as-is (recommended,
   fastest) vs. rewrite them against JAE's adapter interface for consistency? (Likely: wrap
   as-is behind the interface, tidy incrementally.)
3. **Big-tech TLS-gated scrapers** (§7.4) — ship-without-them first (recommended), or wire
   `curl_cffi` now? (Now feasible in Python; may still need a residential IP/proxy.)
4. **RDS engine** — PostgreSQL (recommended; cheap, great SQLAlchemy support) vs. another engine —
   affects nothing until Phase 11 if we stay provider-agnostic.
5. **Auth scope now** — full Flask-JWT auth from Phase 1 (recommended for multi-user readiness) vs.
   a thin single-user stub to move faster? **✅ Decided 2026-07-15: full JWT auth from Phase 1.**
5b. **Frontend reconsider (optional)** — you're now Python end-to-end. Angular SPA + Flask API is
    the plan, but if you'd value *maximum* simplicity/familiarity, Flask + Jinja + HTMX (server-
    rendered, like the old Vialis UI) is a lighter path that still hits the "Claude-website"
    aesthetic. Keeping **Angular** unless you say otherwise — flag if you want to revisit.
    **✅ Decided 2026-07-15: Angular SPA confirmed.**
6. **LinkedIn 2nd-degree** — accept the CSV-only / manual-2nd-degree reality (recommended), or
   scope a bigger effort? (No compliant automated path exists.)
7. **Web-search provider** for interview prep (Phase 10) — defer until then.
8. **Design specifics** — confirm the serif/sans pairing and the exact accent before building the
   component library. **✅ Decided 2026-07-15: Newsreader + Inter + JetBrains Mono, "Ink & Iris"
   dark-first tokens (see Phase 0 spec §3; supersedes §6.1).**
9. **Notification channel** (§7.15) — Slack (recommended, easiest) vs. Telegram (free, trivial) vs.
   WhatsApp (needs Twilio/Meta approval). Recommend shipping Slack + Telegram; WhatsApp only if you
   specifically want it.
10. **Inbound email transport** (§7.16) — start with IMAP-poll or Mailgun (no infra) vs. go
    straight to AWS SES inbound. Recommend IMAP/Mailgun locally, SES in prod.
11. **Auto-deny confidence policy** (§7.16) — confirm the "auto-close only high-confidence,
    single-match rejections, always reversible" rule, or do you want it more/less aggressive?
12. **Background spend budget** (§7.17) — confirm the monthly-cap model for scheduled/background AI
    (the alternative — confirming every scheduled run — defeats the automation). What monthly cap?
13. **Batch cadence** — confirm intraday every ~2h and full batches at 07:00 / 19:00, and your
    timezone. (All configurable, but these are the defaults the scheduler seeds.)

---

## 15. Appendices

### Appendix A — Workday CxS mechanics (the crown-jewel source)

**Endpoint:** `POST https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs`
**Body:** `{"appliedFacets":{}, "limit":20, "offset":0, "searchText":"intern"}`
**Headers:** a **real browser User-Agent** (bare client UA → 403), `Content-Type/Accept:
application/json`. *No cookies, no tokens, no TLS spoofing.*
**Response:** `{ total, jobPostings:[{ title, externalPath, locationsText, postedOn,
bulletFields }] }`

**Three per-company config values:** `tenant` (e.g. `nvidia`), `dc` (datacenter: `wd1/wd3/wd5/
wd103/…`), `site` (the **internal** CxS id — differs from the URL alias; wrong `site` → 403, a
config error, not a bot block).

**Finding `site`:** fetch the careers page with a browser UA and grep for `wday/cxs/{tenant}/
{site}`. Fallbacks: try `/External`, `/Careers`, `/{Tenant}ExternalCareerSite`; then brute-test
candidate ids until `total > 0`.

**Two host layouts:** `myworkdayjobs` (tenant is subdomain — default) and `myworkdaysite` (tenant
in path — e.g. Snap: `tenant:snapchat, dc:wd1, site:snap`), each with its own apply-URL shape.

**Pagination:** `limit` capped at 20; loop `offset` until `>= total`; cap ~25 pages (≈500/company).

**Dates:** list endpoint gives only relative text ("Posted Today", "Posted 30+ Days Ago");
approximate it. **Descriptions:** the detail API returns 406 to external clients — instead fetch
the public apply-URL HTML and regex-extract `og:description` for the full body (Job-Hunter-Pro's
trick).

**Verified tenants to seed:** NVIDIA (`nvidia/wd5/NVIDIAExternalCareerSite`), Micron
(`site:External`), CrowdStrike, Palo Alto Networks, Proofpoint, Qualys, Zendesk, Stem, Arctic
Wolf, Snap. Unlocks Intel/AMD/Qualcomm/Broadcom/Salesforce/ServiceNow/etc. once their tenant/dc/
site are identified.

### Appendix B — Other source mechanics (quick reference)
- **SmartRecruiters:** `GET api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset=` —
  no anti-bot, clean ISO dates, structured location. Cheapest high-value add.
- **Eightfold:** `GET {tenant}.eightfold.ai/api/apply/v2/jobs?domain={domain}&start=&num=10` —
  `num` capped at 10 (slow); add `&query=intern` server-side. Epoch dates; canonical URL provided.
- **Phenom:** `POST {host}/widgets` with `{ddoKey:"refineSearch", keywords:"intern", from, size:50,
  jobs:true}` — server-side intern filter; verify `totalHits > 0` per host first. Clean ISO dates.
- **VC (Consider — a16z/Sequoia):** GET board page → regex `window.serverInitialData = ({...})` →
  pull `csrfToken` → `POST /api-boards/search-jobs` with `X-CSRF-Token` in the same session,
  `query:{internshipOnly:true}`. Anonymous.
- **YC/WAAS:** CSRF from `<meta name="csrf-token">` + `X-Requested-With: XMLHttpRequest`;
  discovery-only (apply needs a WAAS account).
- **Amazon:** `GET amazon.jobs/en/search.json?base_query=intern&country=USA&result_limit=100` —
  full-text `base_query` is the only reliable filter; drop false positives downstream.
- **Google:** server-rendered HTML; regex on `aria-label="Learn more about {TITLE}"` anchors
  (stable vs. obfuscated CSS). Location blank per-card → dedup on company|title|url when empty.

### Appendix C — Scoring dimension defaults (starting weights, user-tunable)
`role_match` 20 · `skills_match` 18 · `seniority_fit` 15 · `company_fit` 12 · `location` 10 ·
`recency` 8 · `comp` 7 · `source_quality` 6 · `application_friction` 4. Each with user intent text.
AI threshold default: deterministic ≥ 55.

### Appendix D — Glossary
- **ATS** — Applicant Tracking System (Greenhouse, Workday, etc.).
- **CxS** — Workday Candidate Experience Suite (the reachable JSON layer).
- **Deterministic score** — the free, weighted, in-process Stage-1 score.
- **Review status** — triage state on a job (New/Tracked/Rejected).
- **Stage** — configurable pipeline step on an application.
- **Tag** — free-form label on an application (e.g. "phone screen").
- **Grounding** — enforcing that tailored/drafted text traces to the user's real material.

### Appendix E — Source repos (reference during the build; do not depend on)
- **Vialis** (`~/Desktop/Vialis`) — Python. Reference for: dedup, two-stage cost gate, learning
  loops, resume tailoring, prompt patterns.
- **job-scraper-main** (`~/Desktop/Vialis/job-scraper-main`) — Python. Reference for: Workday +
  all gated-source mechanics (`scrapers/*.py`), filtering, discovery.
- **Job-Hunter-Pro** (`~/Desktop/Vialis/Job-Hunter-Pro`) — TypeScript. Reference for: scoring
  settings UX, Data Sources page, review_status/stage split, source registry, staleness guard,
  Workday og:description fallback.

---

*End of plan. Start at §13 Phase 0. Before every screen, run the §12 UX-question protocol.*
