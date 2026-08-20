/** Unit tests for DashboardComponent — the post-login briefing: fetches GET /api/dashboard on
 * init and renders quick-action cards, a needs-attention section (stalled apps + follow-ups),
 * high-fit new jobs, the pipeline funnel, and the budget readout; covers loading/error/empty. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { DashboardComponent } from './dashboard.component';

const DASHBOARD = {
  generated_at: '2026-07-30T20:00:00+00:00',
  counts: { new_jobs: 128, active_applications: 12, followups_due: 3, emails_unread: 2, favorites: 232 },
  pipeline: [
    { stage_key: 'applied', stage_name: 'Applied', group: 'open', order: 0, count: 8 },
    { stage_key: 'phone_screen', stage_name: 'Phone Screen', group: 'open', order: 1, count: 0 },
    { stage_key: 'interview', stage_name: 'Interview', group: 'open', order: 2, count: 4 },
    { stage_key: 'rejected', stage_name: 'Rejected', group: 'closed', order: 3, count: 5 },
  ],
  top_matches: [
    {
      job_id: 3,
      company: 'Nvidia',
      title: 'PhD SWE Intern',
      ai_score: 82,
      deterministic_score: 67,
      location: 'US, CA',
      apply_url: 'https://nvidia.example/apply',
    },
  ],
  stale_applications: [
    { application_id: 9, company: 'Airbnb', title: 'Backend Intern', stage_name: 'Applied', days_in_stage: 21 },
  ],
  followups_due: [
    {
      followup_id: 5,
      application_id: 9,
      company: 'Stripe',
      title: 'SWE Intern',
      due_at: '2026-07-30T18:00:00+00:00',
      kind: 'thank_you',
    },
  ],
  budget: {
    month_to_date_usd: 1.42,
    budget_usd: 10,
    remaining_usd: 8.58,
    hard_stop: true,
    alert_threshold_pct: 80,
    over_threshold: false,
  },
};

function setup() {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(DashboardComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flush(http: HttpTestingController, body: Record<string, unknown> = DASHBOARD) {
  http.expectOne((r) => r.url.endsWith('/api/dashboard') && r.method === 'GET').flush(body);
}

function linkTo(el: HTMLElement, text: string): HTMLAnchorElement | undefined {
  return Array.from(el.querySelectorAll('a')).find((a) => a.textContent?.includes(text));
}

describe('DashboardComponent', () => {
  it('shows skeletons while loading', () => {
    const { fixture } = setup();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('jae-skeleton').length).toBeGreaterThan(0);
  });

  it('renders quick-action cards linking to their pages, from the loaded counts', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('128');
    expect(linkTo(el, 'Review new jobs')?.getAttribute('href')).toBe('/inbox');
    expect(linkTo(el, 'Follow-ups due')?.getAttribute('href')).toBe('/follow-ups');
    expect(linkTo(el, 'Unread emails')?.getAttribute('href')).toBe('/emails');
    expect(linkTo(el, 'In pipeline')?.getAttribute('href')).toBe('/pipeline');
  });

  it('renders high-fit job rows (company/title/score) linking to the job detail', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Nvidia');
    expect(el.textContent).toContain('PhD SWE Intern');
    expect(el.textContent).toContain('82');
    expect(linkTo(el, 'Nvidia')?.getAttribute('href')).toBe('/jobs/3');
  });

  it('surfaces stalled applications and due follow-ups under Needs attention', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Needs attention');
    expect(el.textContent).toContain('Airbnb'); // stalled application
    expect(el.textContent).toContain('21d');
    expect(el.textContent).toContain('Stripe'); // follow-up due
    expect(linkTo(el, 'Airbnb')?.getAttribute('href')).toBe('/applications/9');
  });

  it('renders the pipeline funnel with open-stage names and counts', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Pipeline funnel');
    expect(el.textContent).toContain('Applied');
    expect(el.textContent).toContain('Phone Screen');
    expect(el.textContent).toContain('Interview');
    // Closed-group stages are not part of the funnel.
    expect(el.textContent).not.toContain('Rejected');
    expect(linkTo(el, 'Full insights')?.getAttribute('href')).toBe('/insights');
  });

  it('renders the month-to-date and remaining budget figures', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('$1.42');
    expect(el.textContent).toContain('$8.58');
  });

  it('shows calm empty states when nothing needs attention and no matches/apps', async () => {
    const { fixture, http } = setup();
    flush(http, {
      ...DASHBOARD,
      counts: { ...DASHBOARD.counts, emails_unread: 0 },
      pipeline: DASHBOARD.pipeline.map((s) => ({ ...s, count: 0 })),
      top_matches: [],
      stale_applications: [],
      followups_due: [],
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain("You're all caught up");
    expect(el.textContent).toContain('No recent high-fit jobs yet');
    expect(el.textContent).toContain('Track a job from the inbox');
  });

  it('shows an inline error message when the fetch fails', async () => {
    const { fixture, http } = setup();
    http
      .expectOne((r) => r.url.endsWith('/api/dashboard') && r.method === 'GET')
      .flush({ message: 'nope' }, { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain("Couldn't load your dashboard");
  });
});
