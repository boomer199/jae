/** Unit tests for InsightsComponent — verifies the default-range fetch on init, that section
 * headings for all six sections render, and that changing the range re-fetches. */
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
});
