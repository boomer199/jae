/** Unit tests for InsightsComponent — verifies the default-range fetch on init, that section
 * headings for all six sections render, that changing the range re-fetches, that the scoring
 * calibration table + weekly spend trend line render when the payload carries that data, that the
 * empty-state copy shows for a new user even though the backend never emits truly empty arrays
 * (funnel.stages/activity.weeks/spend.weeks/the score histogram are always present), and that the
 * newly spec'd insights (velocity, stuck, discovery funnel, deterministic distribution, by_role,
 * efficiency, materials, by_model) render from a fully populated payload. */
import { vi } from 'vitest';
import { of } from 'rxjs';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { InsightsComponent } from './insights.component';
import { InsightsService } from '../../api/services/insights.service';
import { Insights } from '../../api/models/insights';

const AI_BUCKETS = ['0-9', '10-19', '20-29', '30-39', '40-49', '50-59', '60-69', '70-79', '80-89', '90-100'];
const zeroHistogram = () => AI_BUCKETS.map((bucket) => ({ bucket, count: 0 }));

// A realistic new-user payload: the backend always emits configured stages, week buckets, and the
// full 10-bucket histogram — never empty arrays — so this fixture keeps those non-empty while
// every count is zero, proving the empty-state guards key off real emptiness signals, not length.
const EMPTY: Insights = {
  range: '90d',
  funnel: {
    total_applications: 0,
    stages: [
      { key: 'discovered', name: 'Discovered', reached_count: 0, conversion_from_prev_pct: null },
      { key: 'applied', name: 'Applied', reached_count: 0, conversion_from_prev_pct: null },
    ],
    outcomes: { denominator: 0 },
    velocity: { median_days_to_first_response: null, median_days_to_interview: null },
    stuck: [],
  },
  activity: { weeks: ['2026-W30'], discovered: [0], tracked: [0], advanced: [0], responses: [0] },
  scoring: {
    ai_distribution: zeroHistogram(),
    deterministic_distribution: zeroHistogram(),
    threshold: 70,
    scored_count: 0,
    above_threshold_count: 0,
    discovery_funnel: { discovered: 0, scored: 0, tracked: 0 },
    calibration: [],
  },
  sources: [],
  companies: { top: [], favorites_total: 0, favorites_converted: 0, by_role: [] },
  spend: {
    weeks: ['2026-W30'],
    by_source_series: {
      ai_scoring: [0],
      drafting: [0],
      materials: [0],
      email_classify: [0],
      location_verify: [0],
    },
    total_usd: 0,
    by_source: [],
    by_model: [],
    mtd_usd: 0,
    budget_usd: 0,
    efficiency: { cost_per_job_scored: null, cost_per_application: null, cost_per_material: null },
    materials: { by_kind: [], edited_rate: null },
  },
};

const WITH_CALIBRATION_AND_SPEND_SERIES: Insights = {
  ...EMPTY,
  scoring: {
    ai_distribution: zeroHistogram(),
    deterministic_distribution: zeroHistogram(),
    threshold: 70,
    scored_count: 0,
    above_threshold_count: 0,
    discovery_funnel: { discovered: 0, scored: 0, tracked: 0 },
    calibration: [{ bucket: '85-100', applications: 6, interview_rate: 0.5, response_rate: 0.67 }],
  },
  spend: {
    weeks: ['2026-W01', '2026-W02'],
    by_source_series: { ai_scoring: [1.2, 0.8] },
    total_usd: 2,
    by_source: [],
    by_model: [],
    mtd_usd: 2,
    budget_usd: 50,
    efficiency: {},
    materials: { by_kind: [], edited_rate: null },
  },
};

// A fully populated payload exercising every section added in Part B.
const FULL: Insights = {
  ...EMPTY,
  funnel: {
    total_applications: 12,
    stages: [
      { key: 'applied', name: 'Applied', reached_count: 12, conversion_from_prev_pct: null },
      { key: 'interview', name: 'Interview', reached_count: 4, conversion_from_prev_pct: 0.33 },
    ],
    outcomes: { denominator: 12, response_rate: 0.5, interview_rate: 0.33, offer_rate: 0.1 },
    velocity: { median_days_to_first_response: 6, median_days_to_interview: 14 },
    stuck: [
      { application_id: 1, company: 'Acme Corp', title: 'Backend Engineer', stage_name: 'Interview', days_in_stage: 21 },
    ],
  },
  scoring: {
    ai_distribution: AI_BUCKETS.map((bucket) => ({
      bucket,
      count: { '40-49': 4, '50-59': 3, '60-69': 2, '70-79': 2, '80-89': 1 }[bucket] ?? 0,
    })),
    deterministic_distribution: AI_BUCKETS.map((bucket) => ({
      bucket,
      count: { '10-19': 1, '20-29': 2 }[bucket] ?? 0,
    })),
    threshold: 70,
    scored_count: 12,
    above_threshold_count: 3,
    discovery_funnel: { discovered: 40, scored: 12, tracked: 5 },
    calibration: [],
  },
  companies: {
    top: [{ company: 'Acme Corp', applications: 3, reached_interview: 1 }],
    favorites_total: 2,
    favorites_converted: 1,
    by_role: [{ role: 'Backend', applied: 5, interview: 2, offer: 1 }],
  },
  spend: {
    weeks: ['2026-W01', '2026-W02'],
    by_source_series: { ai_scoring: [1.2, 0.8], drafting: [0, 0] },
    total_usd: 5,
    by_source: [{ source: 'ai_scoring', usd: 2 }],
    by_model: [{ model: 'claude-sonnet', usd: 1.23 }],
    mtd_usd: 5,
    budget_usd: 50,
    efficiency: { cost_per_job_scored: 0.12, cost_per_application: 1.5, cost_per_material: 0.75 },
    materials: { by_kind: [{ kind: 'resume', count: 3 }, { kind: 'cover_letter', count: 2 }], edited_rate: 0.4 },
  },
};

function setup(payload: Insights = EMPTY) {
  TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
  const api = TestBed.inject(InsightsService);
  const spy = vi.spyOn(api, 'getInsights').mockReturnValue(of(payload));
  const fixture = TestBed.createComponent(InsightsComponent);
  fixture.detectChanges();
  return { fixture, spy };
}

describe('InsightsComponent', () => {
  it('fetches the default range on init and renders section headings', async () => {
    const { fixture, spy } = setup();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(spy).toHaveBeenCalledWith({ range: '90d' });
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Funnel');
    expect(text).toContain('Spend');
  });

  it('re-fetches when the range changes', async () => {
    const { fixture, spy } = setup();
    await fixture.whenStable();
    fixture.componentInstance.setRange('30d');
    fixture.detectChanges();
    expect(spy).toHaveBeenCalledWith({ range: '30d' });
  });

  it('renders the scoring calibration table and the weekly spend trend line when present', async () => {
    const { fixture } = setup(WITH_CALIBRATION_AND_SPEND_SERIES);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const text = el.textContent ?? '';
    expect(text).toContain('85-100');
    expect(text).toContain('50%');
    expect(el.querySelector('svg polyline')).toBeTruthy();
  });

  it('shows the empty-state copy for a new user even though funnel/activity/scoring/spend arrays are never truly empty', async () => {
    const { fixture } = setup(EMPTY);
    await fixture.whenStable();
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Not enough data yet — track a few applications to see funnel conversion.');
    expect(text).toContain('Not enough data yet — score some jobs to see the AI score distribution.');
    expect(text).toContain('Not enough data yet — weekly activity will chart here once jobs are discovered.');
    expect(text).toContain('Not enough data yet — a weekly spend trend will chart here once costs are logged.');
  });

  it('renders the newly added insights (velocity, stuck, discovery funnel, deterministic distribution, by_role, efficiency, materials, by_model) from a fully populated payload', async () => {
    const { fixture } = setup(FULL);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const text = el.textContent ?? '';
    // Velocity + efficiency render as label/value pairs (<dt>/<dd>), not colon-joined lines.
    expect(text).toContain('Median days to first response');
    expect(text).toContain('Median days to interview');
    const values = Array.from(el.querySelectorAll('dd')).map((d) => d.textContent?.trim());
    expect(values).toContain('6');
    expect(values).toContain('14');
    expect(text).toContain('Acme Corp');
    expect(text).toContain('Backend Engineer');
    expect(text).toContain('Backend');
    expect(text).toContain('Discovery funnel');
    expect(text).toContain('Deterministic score distribution');
    expect(text).toContain('$0.12');
    expect(text).toContain('resume');
    expect(text).toContain('Edited rate: 40%');
    expect(text).toContain('claude-sonnet');
    expect(text).toContain('$1.23');
  });
});
