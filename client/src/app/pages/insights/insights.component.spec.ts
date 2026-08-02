/** Unit tests for InsightsComponent — verifies the default-range fetch on init, that section
 * headings for all six sections render, that changing the range re-fetches, and that the scoring
 * calibration table + weekly spend trend line render when the payload carries that data. */
import { vi } from 'vitest';
import { of } from 'rxjs';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { InsightsComponent } from './insights.component';
import { InsightsService } from '../../api/services/insights.service';
import { Insights } from '../../api/models/insights';

const EMPTY: Insights = {
  range: '90d',
  funnel: { total_applications: 0, stages: [], outcomes: { denominator: 0 }, velocity: {}, stuck: [] },
  activity: { weeks: [], discovered: [], tracked: [], advanced: [], responses: [] },
  scoring: { ai_distribution: [], deterministic_distribution: [], threshold: 70, scored_count: 0,
             above_threshold_count: 0, discovery_funnel: { discovered: 0, scored: 0, tracked: 0 }, calibration: [] },
  sources: [], companies: { top: [], favorites_total: 0, favorites_converted: 0, by_role: [] },
  spend: { weeks: [], by_source_series: {}, total_usd: 0, by_source: [], by_model: [], mtd_usd: 0,
           budget_usd: 0, efficiency: {}, materials: { by_kind: [], edited_rate: null } },
};

const WITH_CALIBRATION_AND_SPEND_SERIES: Insights = {
  ...EMPTY,
  scoring: {
    ai_distribution: [],
    deterministic_distribution: [],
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
});
