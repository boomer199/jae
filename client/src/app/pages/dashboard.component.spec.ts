/** Unit tests for DashboardComponent — the post-login morning-briefing page: fetches
 * GET /api/dashboard on init and renders stat tiles, top-matches/follow-ups action lists,
 * the pipeline segmented bar, and the budget meter; covers loading/error/empty states. */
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
    scheduling_enabled: true,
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

  it('renders stat tiles linking to their pages, from the loaded payload', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('128');
    expect(el.textContent).toContain('232');
    expect(linkTo(el, 'New jobs')?.getAttribute('href')).toBe('/inbox');
    expect(linkTo(el, 'In flight')?.getAttribute('href')).toBe('/pipeline');
    expect(linkTo(el, 'Follow-ups due')?.getAttribute('href')).toBe('/pipeline');
    expect(linkTo(el, 'Unread emails')?.getAttribute('href')).toBe('/emails');
    expect(linkTo(el, 'Favorites')?.getAttribute('href')).toBe('/favorites');
  });

  it('renders top-match rows (company/title/score) linking to Inbox', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Nvidia');
    expect(el.textContent).toContain('PhD SWE Intern');
    expect(el.textContent).toContain('82');
    const link = linkTo(el, 'Nvidia');
    expect(link?.getAttribute('href')).toBe('/inbox');
  });

  it('renders follow-up rows (company/title/due date) linking to Pipeline', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Stripe');
    const link = linkTo(el, 'Stripe');
    expect(link?.getAttribute('href')).toBe('/pipeline');
  });

  it('renders the pipeline legend (incl. a zero-count stage) sized bar segments by count', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Applied');
    expect(el.textContent).toContain('Phone Screen');
    expect(el.textContent).toContain('Interview');

    const segments = Array.from(el.querySelectorAll('.pipeline-bar > div')) as HTMLElement[];
    expect(segments).toHaveLength(3);
    expect(segments[0].style.flexGrow).toBe('8');
    expect(segments[1].style.flexGrow).toBe('0');
  });

  it('renders the budget meter width and MTD/budget/remaining figures', async () => {
    const { fixture, http } = setup();
    flush(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('$1.42');
    expect(el.textContent).toContain('$10.00');
    expect(el.textContent).toContain('$8.58');
    const bar = el.querySelector('.budget-bar > div') as HTMLElement;
    expect(bar.style.width).toBe('14%');
    expect(bar.classList.contains('bg-accent')).toBe(true);
  });

  it('turns the budget meter warn-colored when over_threshold', async () => {
    const { fixture, http } = setup();
    flush(http, { ...DASHBOARD, budget: { ...DASHBOARD.budget, over_threshold: true } });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const bar = el.querySelector('.budget-bar > div') as HTMLElement;
    expect(bar.classList.contains('bg-warn')).toBe(true);
    expect(bar.classList.contains('bg-accent')).toBe(false);
  });

  it('shows empty states for top matches, follow-ups, and pipeline when their lists are empty', async () => {
    const { fixture, http } = setup();
    flush(http, {
      ...DASHBOARD,
      pipeline: DASHBOARD.pipeline.map((s) => ({ ...s, count: 0 })),
      top_matches: [],
      followups_due: [],
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Nothing new to review');
    expect(el.textContent).toContain("You're caught up");
    expect(el.textContent).toContain('No applications yet');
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
