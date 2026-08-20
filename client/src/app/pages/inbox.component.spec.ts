/** Unit test for InboxComponent — discovered-jobs list + score badges + sort (as before), plus
 * debounced search, the structured filters panel (title/location/source/scores/posted-after) +
 * Clear filters, infinite-scroll pagination, the Run discovery / Run AI scoring actions (incl.
 * progress polling and the no-key 422 path), and the triage additions: review-status tabs,
 * per-row/bulk Track/Reject, and j/k/t/r/o keyboard. */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter, Router } from '@angular/router';
import { InboxComponent } from './inbox.component';
import { JobsService } from '../api/services/jobs.service';
import { TriageService } from '../api/services/triage.service';

function setup() {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(InboxComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushInitialJobs(http: HttpTestingController, overrides: Record<string, unknown> = {}) {
  http
    .expectOne((r) => r.url.includes('/api/jobs'))
    .flush({ items: [], page: 1, per_page: 50, total: 0, ...overrides });
}

function findButton(el: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === text);
  if (!button) throw new Error(`no button found with text "${text}"`);
  return button as HTMLButtonElement;
}

function findStar(el: HTMLElement, company: string): HTMLButtonElement {
  const star = Array.from(el.querySelectorAll('button')).find((b) => b.getAttribute('aria-label')?.includes(company));
  if (!star) throw new Error(`no star button found for "${company}"`);
  return star as HTMLButtonElement;
}

// The advanced filters live behind a Filters toggle now; open the panel so its inputs are in the DOM.
function openFilters(el: HTMLElement): void {
  const toggle = el.querySelector('button[aria-label="Toggle filters"]') as HTMLButtonElement | null;
  if (!toggle) throw new Error('no filters toggle found');
  toggle.dispatchEvent(new Event('click'));
}

describe('InboxComponent', () => {
  // InboxPrefsService is root-provided and persists to localStorage; clear it so each test starts
  // from the default view rather than inheriting a prior test's persisted filter/sort.
  beforeEach(() => localStorage.clear());

  it('lists discovered jobs', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne((r) => r.url.includes('/api/jobs')).flush({
      items: [{ id: 1, company: 'NVIDIA', title: 'SWE Intern — Systems', location: 'Santa Clara, CA',
                source_key: 'workday', date_posted: '2026-07-15', review_status: 'new' }],
      page: 1, per_page: 50, total: 1,
    });
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('SWE Intern — Systems');
  });

  it('renders the title as a link to apply_url when present', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne((r) => r.url.includes('/api/jobs')).flush({
      items: [{ id: 1, company: 'NVIDIA', title: 'SWE Intern — Systems', location: 'Santa Clara, CA',
                source_key: 'workday', date_posted: '2026-07-15', review_status: 'new',
                apply_url: 'https://nvidia.wd5.myworkdayjobs.com/job/123' }],
      page: 1, per_page: 50, total: 1,
    });
    await fixture.whenStable();
    const link = (fixture.nativeElement as HTMLElement).querySelector('a[href="https://nvidia.wd5.myworkdayjobs.com/job/123"]');
    expect(link).toBeTruthy();
    expect(link?.textContent).toContain('SWE Intern — Systems');
    expect(link?.getAttribute('target')).toBe('_blank');
    expect(link?.getAttribute('rel')).toBe('noopener noreferrer');
  });

  it('renders the title as plain text when apply_url is missing', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne((r) => r.url.includes('/api/jobs')).flush({
      items: [{ id: 2, company: 'Anthropic', title: 'Research Intern', location: 'Remote',
                source_key: 'greenhouse', date_posted: '2026-07-14', review_status: 'new', apply_url: null }],
      page: 1, per_page: 50, total: 1,
    });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('a[href]')).toBeNull();
    expect(el.textContent).toContain('Research Intern');
  });

  it('renders a deterministic score badge and an AI score badge when present', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne((r) => r.url.includes('/api/jobs')).flush({
      items: [
        { id: 1, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday',
          date_posted: '2026-07-15', review_status: 'new', deterministic_score: 82, ai_score: 45 },
        { id: 2, company: 'Anthropic', title: 'Research Intern', location: 'Remote', source_key: 'greenhouse',
          date_posted: '2026-07-14', review_status: 'new', deterministic_score: null, ai_score: null },
      ],
      page: 1, per_page: 50, total: 2,
    });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('82');
    expect(el.textContent).toContain('45');
    expect(el.querySelectorAll('jae-score-badge').length).toBe(4);
  });

  it('navigates to /jobs/:id when a row is clicked, without following the apply link', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController).expectOne((r) => r.url.includes('/api/jobs')).flush({
      items: [{ id: 7, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday',
                date_posted: '2026-07-15', review_status: 'new', apply_url: 'https://example.com/job/7' }],
      page: 1, per_page: 50, total: 1,
    });
    await fixture.whenStable();

    const router = TestBed.inject(Router);
    const navSpy = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    const el = fixture.nativeElement as HTMLElement;

    // Clicking the apply link must not also trigger row navigation.
    el.querySelector('a[href]')?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    expect(navSpy).not.toHaveBeenCalled();

    el.querySelector('[role="link"]')?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    expect(navSpy).toHaveBeenCalledWith(['/jobs', 7]);
  });

  it('defaults to deterministic-score sort (best matches first) and re-fetches with the selected sort when changed', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    const listJobsSpy = vi
      .spyOn(jobsService, 'listJobs')
      .mockReturnValue(of({ items: [], page: 1, per_page: 25, total: 0 }));

    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    await fixture.whenStable();

    // Score, highest first, is the default so the best matches sit at the top on first load.
    expect(listJobsSpy).toHaveBeenCalledWith(expect.objectContaining({ sort: 'deterministic_score' }));
    expect(fixture.componentInstance.sort()).toBe('deterministic_score');

    const select = (fixture.nativeElement as HTMLElement).querySelector('select') as HTMLSelectElement;
    expect(select).toBeTruthy();
    select.value = 'ai_score';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    await fixture.whenStable();

    expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ sort: 'ai_score', page: 1 }));
  });

  it('restores the filter/sort view when the component is re-created (navigate to a posting and back)', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    const listJobsSpy = vi
      .spyOn(jobsService, 'listJobs')
      .mockReturnValue(of({ items: [], page: 1, per_page: 25, total: 0 }));

    // Mount the inbox and change the view: a Title filter plus a sort switch.
    const first = TestBed.createComponent(InboxComponent);
    first.detectChanges();
    await first.whenStable();

    const firstEl = first.nativeElement as HTMLElement;
    openFilters(firstEl);
    first.detectChanges();
    const titleInput = firstEl.querySelector('input[placeholder="e.g. Software Engineer"]') as HTMLInputElement;
    titleInput.value = 'Engineer';
    titleInput.dispatchEvent(new Event('input'));
    const sortSelect = firstEl.querySelector('select') as HTMLSelectElement;
    sortSelect.value = 'ai_score';
    sortSelect.dispatchEvent(new Event('change'));
    first.detectChanges();
    await first.whenStable();

    // Navigate away: destroying the component leaves the root InboxPrefsService (and its state) alive.
    first.destroy();

    // Navigate back: a fresh component in the SAME TestBed injector re-seeds from the retained service.
    const second = TestBed.createComponent(InboxComponent);
    second.detectChanges();
    await second.whenStable();

    expect(second.componentInstance.title()).toBe('Engineer');
    expect(second.componentInstance.sort()).toBe('ai_score');
    expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ title: 'Engineer', sort: 'ai_score' }));
  });

  it('debounces search input and re-fetches from page 1 with q', async () => {
    vi.useFakeTimers();
    try {
      TestBed.configureTestingModule({
        providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
      });
      const jobsService = TestBed.inject(JobsService);
      const listJobsSpy = vi
        .spyOn(jobsService, 'listJobs')
        .mockReturnValue(of({ items: [], page: 1, per_page: 25, total: 0 }));

      const fixture = TestBed.createComponent(InboxComponent);
      fixture.detectChanges();

      expect(listJobsSpy).toHaveBeenCalledTimes(1);
      expect(listJobsSpy.mock.calls[0][0]).not.toHaveProperty('q');

      const el = fixture.nativeElement as HTMLElement;
      const search = el.querySelector('input[placeholder="Search company or title"]') as HTMLInputElement;
      expect(search).toBeTruthy();
      search.value = 'nvidia';
      search.dispatchEvent(new Event('input'));

      // No refetch yet -- the debounce hasn't elapsed.
      expect(listJobsSpy).toHaveBeenCalledTimes(1);

      await vi.advanceTimersByTimeAsync(300);

      expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'nvidia', page: 1 }));
    } finally {
      vi.useRealTimers();
    }
  });

  it('setting the date filter re-fetches with posted_after, and Clear filters resets it', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    const listJobsSpy = vi
      .spyOn(jobsService, 'listJobs')
      .mockReturnValue(of({ items: [], page: 1, per_page: 25, total: 0 }));

    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    openFilters(el);
    fixture.detectChanges();
    const dateInput = el.querySelector('input[type="date"]') as HTMLInputElement;
    expect(dateInput).toBeTruthy();
    dateInput.value = '2026-07-01';
    dateInput.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ posted_after: '2026-07-01', page: 1 }));

    const clearButton = findButton(el, 'Clear filters');
    clearButton.dispatchEvent(new Event('click'));
    fixture.detectChanges();

    const lastCall = listJobsSpy.mock.calls.at(-1)?.[0];
    expect(lastCall).not.toHaveProperty('posted_after');
  });

  it('setting the Title and Min score filters issues requests carrying those params, and Clear filters resets them', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      flushInitialJobs(http);
      fixture.detectChanges();

      const el = fixture.nativeElement as HTMLElement;
      openFilters(el);
      fixture.detectChanges();

      const titleInput = el.querySelector('input[placeholder="e.g. Software Engineer"]') as HTMLInputElement;
      expect(titleInput).toBeTruthy();
      titleInput.value = 'Engineer';
      titleInput.dispatchEvent(new Event('input'));
      await vi.advanceTimersByTimeAsync(300);
      fixture.detectChanges();

      let req = http.expectOne((r) => r.url.includes('/api/jobs'));
      expect(req.request.urlWithParams).toContain('title=Engineer');
      req.flush({ items: [], page: 1, per_page: 50, total: 0 });
      fixture.detectChanges();

      // First matching number input is "Min score" (min_deterministic_score); "Min AI score" follows it.
      const minScoreInput = el.querySelector('input[placeholder="0–100"]') as HTMLInputElement;
      expect(minScoreInput).toBeTruthy();
      minScoreInput.value = '75';
      minScoreInput.dispatchEvent(new Event('input'));
      await vi.advanceTimersByTimeAsync(300);
      fixture.detectChanges();

      req = http.expectOne((r) => r.url.includes('/api/jobs'));
      expect(req.request.urlWithParams).toContain('min_deterministic_score=75');
      expect(req.request.urlWithParams).toContain('title=Engineer');
      req.flush({ items: [], page: 1, per_page: 50, total: 0 });
      fixture.detectChanges();

      const clearButton = findButton(el, 'Clear filters');
      clearButton.dispatchEvent(new Event('click'));
      fixture.detectChanges();

      req = http.expectOne((r) => r.url.includes('/api/jobs'));
      expect(req.request.urlWithParams).not.toContain('title=');
      expect(req.request.urlWithParams).not.toContain('min_deterministic_score=');
      req.flush({ items: [], page: 1, per_page: 50, total: 0 });
    } finally {
      vi.useRealTimers();
    }
  });

  it('checking "Favorites only" re-fetches with favorites_only: true, and Clear filters resets it', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    const listJobsSpy = vi
      .spyOn(jobsService, 'listJobs')
      .mockReturnValue(of({ items: [], page: 1, per_page: 25, total: 0 }));

    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();

    expect(listJobsSpy.mock.calls[0][0]).not.toHaveProperty('favorites_only');

    const el = fixture.nativeElement as HTMLElement;
    openFilters(el);
    fixture.detectChanges();
    const favCheckbox = el.querySelector('input[aria-label="Favorites only"]') as HTMLInputElement;
    expect(favCheckbox).toBeTruthy();
    favCheckbox.checked = true;
    favCheckbox.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ favorites_only: true, page: 1 }));

    const clearButton = findButton(el, 'Clear filters');
    clearButton.dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(listJobsSpy.mock.calls.at(-1)?.[0]).not.toHaveProperty('favorites_only');
  });

  it('clamps an out-of-range Min score input to 100 before sending it (backend rejects >100)', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      flushInitialJobs(http);
      fixture.detectChanges();

      const el = fixture.nativeElement as HTMLElement;
      openFilters(el);
      fixture.detectChanges();
      const minScoreInput = el.querySelector('input[placeholder="0–100"]') as HTMLInputElement;
      expect(minScoreInput).toBeTruthy();
      minScoreInput.value = '150';
      minScoreInput.dispatchEvent(new Event('input'));
      await vi.advanceTimersByTimeAsync(300);
      fixture.detectChanges();

      const req = http.expectOne((r) => r.url.includes('/api/jobs'));
      expect(req.request.urlWithParams).toContain('min_deterministic_score=100');
      req.flush({ items: [], page: 1, per_page: 50, total: 0 });
    } finally {
      vi.useRealTimers();
    }
  });

  it('stops loading and surfaces an error if listJobs fails, instead of spinning forever', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    vi.spyOn(jobsService, 'listJobs').mockReturnValue(throwError(() => new Error('boom')));

    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    await fixture.whenStable();

    const component = fixture.componentInstance;
    expect(component.loading()).toBe(false);
    const message = component.listError();
    expect(message).toBeTruthy();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain(message ?? '');
  });

  it('loadMore loads the next page and appends items, stopping once total is reached', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    const page1 = { items: [{ id: 1, company: 'A', title: 'Job A' }], page: 1, per_page: 1, total: 2 };
    const page2 = { items: [{ id: 2, company: 'B', title: 'Job B' }], page: 2, per_page: 1, total: 2 };
    const listJobsSpy = vi
      .spyOn(jobsService, 'listJobs')
      .mockReturnValueOnce(of(page1))
      .mockReturnValueOnce(of(page2));

    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;

    expect(component.items().length).toBe(1);

    component.loadMore();
    fixture.detectChanges();

    expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));
    expect(component.items().map((j) => j.id)).toEqual([1, 2]);

    // Total (2) reached -- a further call must not fire another request.
    component.loadMore();
    expect(listJobsSpy).toHaveBeenCalledTimes(2);
  });

  it('Run discovery starts a run, polls progress to done, and refetches the list', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      flushInitialJobs(http);
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      const runButton = findButton(el(), 'Run discovery');
      runButton.dispatchEvent(new Event('click'));

      http.expectOne((r) => r.url.endsWith('/api/discovery/run') && r.method === 'POST').flush({ token: 'tok-disc' });
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      http
        .expectOne((r) => r.url.endsWith('/api/discovery/runs/tok-disc'))
        .flush({ status: 'done', done: 3, total: 3, stage: 'done' });
      fixture.detectChanges();

      flushInitialJobs(http);
      fixture.detectChanges();

      expect(el().textContent).toContain('done');
    } finally {
      vi.useRealTimers();
    }
  });

  it('Run AI scoring estimates, shows the cost-confirm dialog, confirms with expected_count, and polls to done', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      flushInitialJobs(http);
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      const runButton = findButton(el(), 'Run AI scoring');
      runButton.dispatchEvent(new Event('click'));

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
        .flush({ eligible: 5, capped: 5, model: 'claude-haiku-4-5', est_cost_usd: 0.05 });
      fixture.detectChanges();

      expect(el().textContent).toContain('Score ≈5 on claude-haiku-4-5, est $0.05 — runs on your key.');

      const confirmButton = findButton(el(), 'Confirm');
      confirmButton.dispatchEvent(new Event('click'));

      const runReq = http.expectOne((r) => r.url.endsWith('/api/scoring/ai/run') && r.method === 'POST');
      expect(runReq.request.body).toEqual({ expected_count: 5 });
      runReq.flush({ token: 'tok-ai' });
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/run/tok-ai'))
        .flush({ status: 'done', done: 5, total: 5, stage: 'done', scored: 5 });
      fixture.detectChanges();

      flushInitialJobs(http);
      fixture.detectChanges();

      expect(el().querySelector('[role="alertdialog"]')).toBeNull();
      expect(el().textContent).toContain('done');
    } finally {
      vi.useRealTimers();
    }
  });

  it('surfaces "Add your Anthropic key in Settings" on a 422 from runAiScoring', async () => {
    const { fixture, http } = setup();
    flushInitialJobs(http);
    fixture.detectChanges();

    const el = () => fixture.nativeElement as HTMLElement;
    const runButton = findButton(el(), 'Run AI scoring');
    runButton.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
      .flush({ eligible: 0, capped: 0, model: 'claude-haiku-4-5', est_cost_usd: 0 });
    await fixture.whenStable();
    fixture.detectChanges();

    const confirmButton = findButton(el(), 'Confirm');
    confirmButton.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/scoring/ai/run') && r.method === 'POST')
      .flush({ message: 'Add your Anthropic key in Settings.' }, { status: 422, statusText: 'Unprocessable Entity' });
    await fixture.whenStable();

    expect(el().textContent).toContain('Add your Anthropic key in Settings');
    expect(el().querySelector('[role="alertdialog"]')).toBeNull();
  });

  it('defaults the review-status tab to "new" and switching to "Tracked" resets to page 1', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const jobsService = TestBed.inject(JobsService);
    const listJobsSpy = vi
      .spyOn(jobsService, 'listJobs')
      .mockReturnValue(of({ items: [], page: 1, per_page: 25, total: 0 }));

    const fixture = TestBed.createComponent(InboxComponent);
    fixture.detectChanges();
    await fixture.whenStable();

    expect(listJobsSpy).toHaveBeenCalledWith(expect.objectContaining({ review_status: 'new' }));

    const el = fixture.nativeElement as HTMLElement;
    const trackedTab = Array.from(el.querySelectorAll('[role="tab"]')).find((b) => b.textContent?.trim() === 'Tracked');
    expect(trackedTab).toBeTruthy();
    trackedTab?.dispatchEvent(new Event('click'));
    fixture.detectChanges();
    await fixture.whenStable();

    expect(listJobsSpy).toHaveBeenLastCalledWith(expect.objectContaining({ review_status: 'tracked', page: 1 }));
  });

  it('clicking Track on a row calls trackJob({ job_id }) and removes the row from items', async () => {
    const { fixture, http } = setup();
    const triage = TestBed.inject(TriageService);
    const trackSpy = vi
      .spyOn(triage, 'trackJob')
      .mockReturnValue(of({ id: 1, job_id: 5, stage_id: 1, stage_entered_at: '2026-07-20T00:00:00Z' }));
    flushInitialJobs(http, {
      items: [{ id: 5, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday' }],
      total: 1,
    });
    fixture.detectChanges();
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Track').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(trackSpy).toHaveBeenCalledWith({ job_id: 5 });
    expect(fixture.componentInstance.items().length).toBe(0);
  });

  it('clicking Reject on a row calls rejectJob({ job_id }) and removes the row from items', async () => {
    const { fixture, http } = setup();
    const triage = TestBed.inject(TriageService);
    const rejectSpy = vi.spyOn(triage, 'rejectJob').mockReturnValue(of({ id: 5, review_status: 'rejected' }));
    flushInitialJobs(http, {
      items: [{ id: 5, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday' }],
      total: 1,
    });
    fixture.detectChanges();
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Reject').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(rejectSpy).toHaveBeenCalledWith({ job_id: 5 });
    expect(fixture.componentInstance.items().length).toBe(0);
  });

  it('reverts the row if trackJob errors', async () => {
    const { fixture, http } = setup();
    const triage = TestBed.inject(TriageService);
    vi.spyOn(triage, 'trackJob').mockReturnValue(throwError(() => new Error('boom')));
    flushInitialJobs(http, {
      items: [{ id: 5, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday' }],
      total: 1,
    });
    fixture.detectChanges();
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Track').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    await fixture.whenStable();

    expect(fixture.componentInstance.items().map((j) => j.id)).toEqual([5]);
  });

  it('keyboard j/k move the focused row and t tracks it, without hijacking while search is focused', async () => {
    const { fixture, http } = setup();
    const triage = TestBed.inject(TriageService);
    const trackSpy = vi.spyOn(triage, 'trackJob').mockReturnValue(of({ id: 1, job_id: 1, stage_id: 1 }));
    flushInitialJobs(http, {
      items: [
        { id: 1, company: 'A', title: 'Job A', location: 'Remote', source_key: 'workday' },
        { id: 2, company: 'B', title: 'Job B', location: 'Remote', source_key: 'workday' },
      ],
      total: 2,
    });
    fixture.detectChanges();
    await fixture.whenStable();

    const component = fixture.componentInstance;
    expect(component.focusedIndex()).toBe(-1);

    // While the search box is focused, j/k must not move the row focus.
    const el = fixture.nativeElement as HTMLElement;
    const search = el.querySelector('input[placeholder="Search company or title"]') as HTMLInputElement;
    search.focus();
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'j' }));
    expect(component.focusedIndex()).toBe(-1);
    search.blur();

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'j' }));
    fixture.detectChanges();
    expect(component.focusedIndex()).toBe(0);

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'j' }));
    fixture.detectChanges();
    expect(component.focusedIndex()).toBe(1);

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k' }));
    fixture.detectChanges();
    expect(component.focusedIndex()).toBe(0);

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 't' }));
    fixture.detectChanges();

    expect(trackSpy).toHaveBeenCalledWith({ job_id: 1 });
    expect(component.items().map((j) => j.id)).toEqual([2]);
  });

  it('selecting rows and clicking "Track selected" calls trackJob for each selected id', async () => {
    const { fixture, http } = setup();
    const triage = TestBed.inject(TriageService);
    const trackSpy = vi.spyOn(triage, 'trackJob').mockReturnValue(of({ id: 1, job_id: 1, stage_id: 1 }));
    flushInitialJobs(http, {
      items: [
        { id: 1, company: 'A', title: 'Job A', location: 'Remote', source_key: 'workday' },
        { id: 2, company: 'B', title: 'Job B', location: 'Remote', source_key: 'workday' },
      ],
      total: 2,
    });
    fixture.detectChanges();
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const rowCheckboxes = Array.from(el.querySelectorAll('input[aria-label^="Select "]')).filter(
      (c) => c.getAttribute('aria-label') !== 'Select all loaded',
    ) as HTMLInputElement[];
    expect(rowCheckboxes.length).toBe(2);
    for (const box of rowCheckboxes) {
      box.checked = true;
      box.dispatchEvent(new Event('change'));
    }
    fixture.detectChanges();

    findButton(el, 'Track selected').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(trackSpy).toHaveBeenCalledWith({ job_id: 1 });
    expect(trackSpy).toHaveBeenCalledWith({ job_id: 2 });
    expect(trackSpy).toHaveBeenCalledTimes(2);
    expect(fixture.componentInstance.items().length).toBe(0);
  });

  it("clicking a row's star calls addFavorite with the company and does not navigate", async () => {
    const { fixture, http } = setup();
    flushInitialJobs(http, {
      items: [{ id: 5, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday' }],
      total: 1,
    });
    http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET').flush([]);
    await fixture.whenStable();
    fixture.detectChanges();

    const router = TestBed.inject(Router);
    const navSpy = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    const el = fixture.nativeElement as HTMLElement;
    const star = findStar(el, 'NVIDIA');
    expect(star.getAttribute('aria-label')).toBe('Favorite NVIDIA');

    star.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    expect(navSpy).not.toHaveBeenCalled();
    const req = http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'POST');
    expect(req.request.body).toEqual({ company: 'NVIDIA' });
    req.flush({ id: 1, company: 'NVIDIA', job_source_id: null });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(findStar(el, 'NVIDIA').getAttribute('aria-label')).toBe('Unfavorite NVIDIA');
  });

  it('a row for an already-favorited company shows a filled star, and clicking it calls deleteFavorite', async () => {
    const { fixture, http } = setup();
    flushInitialJobs(http, {
      items: [{ id: 5, company: 'NVIDIA', title: 'SWE Intern', location: 'Santa Clara, CA', source_key: 'workday' }],
      total: 1,
    });
    http
      .expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET')
      .flush([{ id: 9, company: 'NVIDIA', job_source_id: null }]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const star = findStar(el, 'NVIDIA');
    expect(star.getAttribute('aria-label')).toBe('Unfavorite NVIDIA');
    expect(star.getAttribute('aria-pressed')).toBe('true');

    star.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    http.expectOne((r) => r.url.endsWith('/api/favorites/9') && r.method === 'DELETE').flush(null);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(findStar(el, 'NVIDIA').getAttribute('aria-label')).toBe('Favorite NVIDIA');
  });

  it('keeps the advanced filters collapsed by default and reveals them via the Filters toggle', async () => {
    const { fixture, http } = setup();
    flushInitialJobs(http);
    fixture.detectChanges();
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    // Search and sort stay in the always-visible toolbar; the structured filters start hidden.
    expect(el.querySelector('input[placeholder="Search company or title"]')).toBeTruthy();
    expect(el.querySelector('input[placeholder="e.g. Software Engineer"]')).toBeNull();

    openFilters(el);
    fixture.detectChanges();

    expect(el.querySelector('input[placeholder="e.g. Software Engineer"]')).toBeTruthy();
    expect(el.querySelector('input[type="date"]')).toBeTruthy();
  });
});
