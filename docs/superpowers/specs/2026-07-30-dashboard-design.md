# JAE Dashboard (Home) — Design Spec

**Goal:** Replace the empty `/dashboard` stub with a "morning briefing" home page — the at-a-glance command center that answers, in one screen: *what's new to look at, what's in flight, what's due, and am I within budget.*

**Scope:** Reuses the existing `/dashboard` route + `DashboardComponent` (currently an empty-state placeholder). One new backend aggregate endpoint. No nav change (Dashboard is already the post-login landing + a top shell link). Frontend-heavy; all visuals from the existing "Ink & Iris" tokens + UI primitives — no new dependencies, no chart library (any viz is hand-rolled with divs/SVG + tokens).

---

## Design decisions (delegated — these are final)

1. **One aggregate endpoint, server-side.** `GET /api/dashboard` returns a single composed payload (~7 scoped queries) rather than the client fanning out to 6 endpoints + aggregating. Cheaper, simpler component, one loading state.
2. **Morning-briefing framing.** Sections ordered by what the user acts on first: new matches to triage → follow-ups due → pipeline health → budget.
3. **Action-forward.** Every list item and tile links to the page where the user acts (inbox, pipeline, emails, favorites). The dashboard surfaces and routes; it doesn't become a fourth place to do triage.
4. **Ink & Iris, dark-first, no pills.** `jae-card` section wrappers, `jae-stat-tile` for counts, `jae-score-badge` for match scores, the automation-panel progress-bar idiom for the budget meter, `jae-skeleton` while loading, `jae-empty-state` per empty list. `tabular-nums` on every number; serif (Newsreader) section headings; accent `#6E5DE7` for the primary meter/bars. `rounded-card`/`rounded-control` only.

---

## Data contract — `GET /api/dashboard` (operationId `getDashboard`, `@jwt_required`)

All data scoped to `current_user_id()`. Datetimes serialize via the existing `UTCDateTime` field (+00:00 offset).

```jsonc
{
  "generated_at": "2026-07-30T20:00:00+00:00",
  "counts": {
    "new_jobs": 128,            // Job: review_status == 'new'
    "active_applications": 12,  // Application in a non-closed stage
    "followups_due": 3,         // FollowUp: status pending & due_at <= now
    "emails_unread": 2,         // reuse emails unread-count logic (status new/classified)
    "favorites": 232            // FavoriteCompany count
  },
  "pipeline": [                 // every stage, ordered by stage.order, LEFT JOIN so empties show 0
    { "stage_key": "applied", "stage_name": "Applied", "group": "active", "order": 1, "count": 8 }
  ],
  "top_matches": [              // Job: review_status=='new', ORDER BY ai_score DESC NULLS LAST,
                                //   deterministic_score DESC; LIMIT 6
    { "job_id": 3, "company": "Nvidia", "title": "PhD SWE Intern",
      "ai_score": 82, "deterministic_score": 67, "location": "US, CA", "apply_url": "https://…" }
  ],
  "followups_due": [           // FollowUp due now, JOIN application→job; ORDER BY due_at; LIMIT 6
    { "followup_id": 5, "application_id": 9, "company": "Stripe", "title": "SWE Intern",
      "due_at": "2026-07-30T18:00:00+00:00", "kind": "thank_you" }
  ],
  "budget": {                  // reuse the computation behind GET /api/spend/status
    "month_to_date_usd": 1.42, "budget_usd": 10.0, "remaining_usd": 8.58,
    "hard_stop": true, "over_threshold": false, "scheduling_enabled": true
  }
}
```

**Backend notes**
- New blueprint `src/jae/api/dashboard.py`, registered in `src/jae/api/__init__.py`. Marshmallow `DashboardSchema` with nested schemas (`DashboardCountsSchema`, `PipelineStageStatSchema`, `TopMatchSchema`, `FollowUpDueSchema`, `DashboardBudgetSchema`).
- `active_applications` / `pipeline.group`: derive "closed" from `Stage.group` / `Stage.closed_reason` — confirm the exact closed-group value in `stages.py` seed and reuse it (do not hardcode a guess in the plan without checking).
- **Reuse, don't duplicate, the budget math.** Factor the `/api/spend/status` computation (`src/jae/api/spend.py`) into a shared helper both endpoints call, so the numbers can never drift.
- `top_matches` scoring order must match how the Inbox sorts (`sort=ai_score`) so the dashboard's "top" == the inbox's top.

---

## Layout

Responsive 12-col grid inside the page container:

```
┌───────────────────────────────────────────────────────────────┐
│  Dashboard            <muted one-line summary of the day>       │  header
├───────────────────────────────────────────────────────────────┤
│ [new jobs] [in flight] [follow-ups due] [emails] [favorites]    │  jae-stat-tile row (wraps on narrow)
├─────────────────────────────────┬─────────────────────────────┤
│  Top matches to review          │  Pipeline                    │
│  (jae-card: 5–6 rows, each       │  (jae-card: segmented bar +  │
│   company/title + score-badge   │   per-stage counts, ordered) │
│   → links to Inbox)             │                              │
│                                 ├─────────────────────────────┤
│  Follow-ups due                 │  Budget                      │
│  (jae-card: rows w/ due date    │  (jae-card: MTD vs budget    │
│   → links to Pipeline)          │   progress bar + 3 figures)  │
└─────────────────────────────────┴─────────────────────────────┘
```
- Wide (≥ `lg`): left column (matches + follow-ups, the action lists) ~7/12; right column (pipeline + budget, the status readouts) ~5/12. Narrow: single column, stacked in the order above.
- **Pipeline segmented bar:** a `bg-raised` track split into per-stage segments sized by count share (flex-grow by count), each a token color, with a legend row of `stage_name · count` (`tabular-nums`). No pills — plain rounded-control segments.
- **Budget meter:** the automation-panel idiom — `bg-raised` track + inner `bg-accent` (→ `bg-warn` when `over_threshold`) sized `[style.width.%]`; three `jae-stat-tile`s (MTD / Budget / Remaining).

**Per-section states**
- Loading: `jae-skeleton` blocks in each card (single `loading` signal from the one fetch).
- Error: one inline `text-danger` message replacing the grid ("Couldn't load your dashboard").
- Empty: `jae-empty-state` inside the relevant card — Top matches → "Nothing new to review — discovery will surface fresh matches."; Follow-ups → "You're caught up — no follow-ups due."; Pipeline → "No applications yet — track a job from the Inbox."

---

## Frontend implementation

- Replace `DashboardComponent` body (keep the file + route). Standalone, `OnPush`, zoneless, signals — mirror `emails.component.ts`.
- `inject(DashboardService)` (generated by codegen after the endpoint lands); fetch `getDashboard()` in the constructor; `data = signal<Dashboard|null>(null)`, `loading = signal(true)`, `loadError = signal<string|null>(null)`.
- `computed()` for derived display: budget percent, summary line ("3 new high-matches · 3 follow-ups due"), pipeline segment widths.
- Links via `routerLink`: tiles + list rows route to `/inbox`, `/pipeline`, `/emails`, `/favorites`.

## Testing

- **Backend** (`tests/test_dashboard.py`): seed a user with jobs (mixed `review_status`, scores), applications across stages, a due + a not-due follow-up, favorites, spend logs. Assert: counts correct; `pipeline` includes empty stages ordered by `order`; `top_matches` ordering (ai_score desc, nulls last) + limit; `followups_due` only due ones, ordered, limited; budget fields present + equal to `/api/spend/status`. **Multi-user isolation:** a second user's rows never appear.
- **Frontend** (`dashboard.component.spec.ts`): renders tiles + lists from a mocked `DashboardService`; loading → skeletons; empty payload → empty states; error → inline message. No-pill guard already covered globally by `design-rules.spec.ts`.

## Out of scope (YAGNI)
Score histogram/charts, a recent-activity feed, date-range filters, per-tile customization, live polling (a single fetch on load is enough; the page is a launchpad, not a monitor).
```
