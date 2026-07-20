/** Unit tests for ScoringSettingsComponent — dimension rendering, the free client-side live
 * re-rank preview (no HTTP call on slider move), the debounced AI-threshold estimate, Save, and
 * the cost-confirm-gated AI-scoring run + progress-poll flow (incl. the no-key 422 path). */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ScoringSettingsComponent } from './scoring-settings.component';

const PROFILE = {
  id: 1,
  ai_threshold: 70,
  ai_model: null,
  per_run_cap: 200,
  dimensions: [
    {
      id: 1,
      key: 'role_match',
      weight: 20,
      intent_text: 'Target backend roles.',
      config: { include_titles: [], required: true, min_raw: 60 },
      position: 0,
    },
    { id: 2, key: 'location', weight: 12, intent_text: 'Prefer remote.', config: { remote_ok: true, preferred: [], acceptable: [] }, position: 1 },
  ],
};

const JOBS_PAGE = {
  items: [
    { id: 2, company: 'Globex', title: 'Backend Engineer', location: 'Remote', source_key: 'greenhouse', date_posted: null, review_status: 'new', deterministic_score: 62, ai_score: null },
    { id: 1, company: 'Acme', title: 'Platform Engineer', location: 'Remote', source_key: 'lever', date_posted: null, review_status: 'new', deterministic_score: 50, ai_score: null },
  ],
  page: 1,
  per_page: 50,
  total: 2,
};

const JOB_DETAIL_ACME = {
  id: 1,
  company: 'Acme',
  title: 'Platform Engineer',
  deterministic_score: 50,
  deterministic_breakdown: { role_match: { raw: 20, weight: 20 }, location: { raw: 100, weight: 12 } },
};

const JOB_DETAIL_GLOBEX = {
  id: 2,
  company: 'Globex',
  title: 'Backend Engineer',
  deterministic_score: 62,
  deterministic_breakdown: { role_match: { raw: 100, weight: 20 }, location: { raw: 0, weight: 12 } },
};

const AI_ESTIMATE = { eligible: 3, capped: 3, model: 'claude-haiku-4-5', est_cost_usd: 0.03 };

function setup() {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(ScoringSettingsComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

async function flushInitialLoad(http: HttpTestingController) {
  http.expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'GET').flush(PROFILE);
  http.expectOne((r) => r.url.endsWith('/api/jobs')).flush(JOBS_PAGE);
  // getJob requests fire in the order the ids were mapped (Globex id=2 first row, Acme id=1 second)
  http.expectOne((r) => r.url.endsWith('/api/jobs/2')).flush(JOB_DETAIL_GLOBEX);
  http.expectOne((r) => r.url.endsWith('/api/jobs/1')).flush(JOB_DETAIL_ACME);
  http.expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate')).flush(AI_ESTIMATE);
}

describe('ScoringSettingsComponent', () => {
  it('renders a weight slider and intent textarea per loaded dimension', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Role match');
    expect(el.textContent).toContain('Location');
    expect(el.querySelectorAll('input[type="range"][aria-label="Role match weight"]').length).toBe(1);
    expect(el.querySelectorAll('textarea').length).toBeGreaterThanOrEqual(2);
    const textareas = Array.from(el.querySelectorAll('textarea')) as HTMLTextAreaElement[];
    expect(textareas.some((t) => t.value === 'Target backend roles.')).toBe(true);
  });

  it('shows the debounced AI-threshold estimate as "≈N · est $X"', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('≈3');
    expect(el.textContent).toContain('est $0.03');
  });

  it('moving a weight slider re-sorts the live preview with no HTTP call', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const rowsBefore = Array.from(el.querySelectorAll('.font-serif')).map((n) => n.textContent);
    // Default weights: Globex=62, Acme=50 -> Globex ranks first.
    const previewText = () => (fixture.nativeElement as HTMLElement).textContent ?? '';
    const globexIndexBefore = previewText().indexOf('Globex');
    const acmeIndexBefore = previewText().indexOf('Acme');
    expect(globexIndexBefore).toBeGreaterThan(-1);
    expect(globexIndexBefore).toBeLessThan(acmeIndexBefore);

    const locationSlider = el.querySelector('input[type="range"][aria-label="Location weight"]') as HTMLInputElement;
    expect(locationSlider).toBeTruthy();
    locationSlider.value = '100';
    locationSlider.dispatchEvent(new Event('input'));
    await fixture.whenStable();

    // No new HTTP request should have fired from moving the slider.
    http.verify();

    const globexIndexAfter = previewText().indexOf('Globex');
    const acmeIndexAfter = previewText().indexOf('Acme');
    expect(acmeIndexAfter).toBeLessThan(globexIndexAfter);
    void rowsBefore;
  });

  it('Save calls updateScoringProfile', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const saveButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Save');
    expect(saveButton).toBeTruthy();
    saveButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'PUT');
    expect(req.request.body.ai_threshold).toBe(70);
    expect(req.request.body.dimensions.length).toBe(2);
    req.flush(PROFILE);
    await Promise.resolve();
    await Promise.resolve();
    http.expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate')).flush(AI_ESTIMATE);
    await fixture.whenStable();

    expect(el.textContent).toContain('Saved.');
  });

  it('Run AI scoring estimates, shows the cost-confirm dialog, confirms, and polls to done', async () => {
    // The progress poll uses rxjs timer(0, POLL_MS); fake timers must be active *before* that
    // subscription is created so its scheduling is intercepted (not just before advancing).
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      await flushInitialLoad(http);
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      const runButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Run AI scoring');
      expect(runButton).toBeTruthy();
      runButton?.dispatchEvent(new Event('click'));

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
        .flush({ eligible: 5, capped: 5, model: 'claude-haiku-4-5', est_cost_usd: 0.05 });
      fixture.detectChanges();
      expect(el().textContent).toContain('Score ≈5 on claude-haiku-4-5, est $0.05 — runs on your key.');

      const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
      expect(confirmButton).toBeTruthy();
      confirmButton?.dispatchEvent(new Event('click'));

      const runReq = http.expectOne((r) => r.url.endsWith('/api/scoring/ai/run') && r.method === 'POST');
      // The confirmed count from the cost-confirm dialog (capped=5) must be sent through so the
      // backend can clamp the run to it -- closing the estimate->run TOCTOU window.
      expect(runReq.request.body).toEqual({ expected_count: 5 });
      runReq.flush({ token: 'tok1' });
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/run/tok1'))
        .flush({ status: 'done', done: 5, total: 5, stage: 'done', scored: 5 });
      fixture.detectChanges();

      expect(el().querySelector('[role="alertdialog"]')).toBeNull();
      expect(el().textContent).toContain('done');

      http.expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate')).flush(AI_ESTIMATE);
      http.expectOne((r) => r.url.endsWith('/api/jobs')).flush({ items: [], page: 1, per_page: 50, total: 0 });
      fixture.detectChanges();
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows "scored top N of M" instead of silently truncating when the run is capped', async () => {
    // Spec §5: "never silent truncation" -- when the run's progress reports eligible > capped
    // (the safety-cap or the confirmed-count clamp bit), the UI must say so explicitly rather
    // than only showing the raw done/total counts.
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      await flushInitialLoad(http);
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      const runButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Run AI scoring');
      runButton?.dispatchEvent(new Event('click'));

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
        .flush({ eligible: 12, capped: 3, model: 'claude-haiku-4-5', est_cost_usd: 0.03 });
      fixture.detectChanges();

      const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
      confirmButton?.dispatchEvent(new Event('click'));

      http.expectOne((r) => r.url.endsWith('/api/scoring/ai/run') && r.method === 'POST').flush({ token: 'tok-capped' });
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/run/tok-capped'))
        .flush({ status: 'running', done: 1, total: 3, stage: 'scoring', eligible: 12, capped: 3 });
      fixture.detectChanges();

      expect(el().textContent).toContain('scored top 3 of 12');
    } finally {
      vi.useRealTimers();
    }
  });

  it('surfaces "Add your Anthropic key in Settings" on a 422 instead of running', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = () => fixture.nativeElement as HTMLElement;
    const runButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Run AI scoring');
    runButton?.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
      .flush({ eligible: 0, capped: 0, model: 'claude-haiku-4-5', est_cost_usd: 0 });
    await fixture.whenStable();

    const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
    confirmButton?.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/scoring/ai/run') && r.method === 'POST')
      .flush({ message: 'Add your Anthropic key in Settings.' }, { status: 422, statusText: 'Unprocessable Entity' });
    await fixture.whenStable();

    expect(el().textContent).toContain('Add your Anthropic key in Settings');
    expect(el().querySelector('[role="alertdialog"]')).toBeNull();
  });

  it('stops loading and surfaces an error when the initial profile load fails', async () => {
    const { fixture, http } = setup();
    http.expectOne((r) => r.url.endsWith('/api/jobs')).flush(JOBS_PAGE);
    http.expectOne((r) => r.url.endsWith('/api/jobs/2')).flush(JOB_DETAIL_GLOBEX);
    http.expectOne((r) => r.url.endsWith('/api/jobs/1')).flush(JOB_DETAIL_ACME);
    http
      .expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'GET')
      .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    // No stuck skeleton loaders forever, and no crash rendering dimensions that never loaded.
    expect(el.querySelectorAll('jae-skeleton').length).toBe(0);
    expect(el.textContent).toContain('Could not load scoring settings.');
  });

  it('resets estimating and surfaces an error when the AI estimate call fails', async () => {
    const { fixture, http } = setup();
    http.expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'GET').flush(PROFILE);
    http.expectOne((r) => r.url.endsWith('/api/jobs')).flush(JOBS_PAGE);
    http.expectOne((r) => r.url.endsWith('/api/jobs/2')).flush(JOB_DETAIL_GLOBEX);
    http.expectOne((r) => r.url.endsWith('/api/jobs/1')).flush(JOB_DETAIL_ACME);
    http
      .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
      .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    // Not stuck on "Estimating…" forever, and a message is shown instead.
    expect(el.textContent).not.toContain('Estimating…');
    expect(el.textContent).toContain('Could not load the AI cost estimate.');
  });

  it('surfaces an error and stops saving when Save fails', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const saveButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Save');
    saveButton?.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'PUT')
      .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();

    // saving() resets (button re-enabled) and a message is shown -- not a silently-swallowed
    // failure that leaves the user unsure whether their edits were saved.
    expect((saveButton as HTMLButtonElement).disabled).toBe(false);
    expect(saveButton?.textContent?.trim()).toBe('Save');
    expect(el.textContent).toContain('Could not save. Try again.');
    expect(el.textContent).not.toContain('Saved.');
  });

  it('re-enables Run AI scoring and surfaces an error when the progress poll fails', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      await flushInitialLoad(http);
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      // The button element's identity is stable across re-renders (only its text/disabled
      // state change), so capture it once rather than re-querying by its (changing) text.
      const runButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Run AI scoring') as HTMLButtonElement;
      expect(runButton).toBeTruthy();
      runButton.dispatchEvent(new Event('click'));

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate'))
        .flush({ eligible: 5, capped: 5, model: 'claude-haiku-4-5', est_cost_usd: 0.05 });
      fixture.detectChanges();

      const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
      confirmButton?.dispatchEvent(new Event('click'));

      http.expectOne((r) => r.url.endsWith('/api/scoring/ai/run') && r.method === 'POST').flush({ token: 'tok-poll-fail' });
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      // aiRunning() is now true -- the button reads "Running…" and is disabled.
      expect(runButton.disabled).toBe(true);
      expect(runButton.textContent?.trim()).toBe('Running…');

      http
        .expectOne((r) => r.url.endsWith('/api/scoring/ai/run/tok-poll-fail'))
        .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();

      // Not stuck "Running…" forever -- the button is re-enabled and an error is shown.
      expect(runButton.disabled).toBe(false);
      expect(runButton.textContent?.trim()).toBe('Run AI scoring');
      expect(el().textContent).toContain('Lost connection while checking AI scoring progress.');
    } finally {
      vi.useRealTimers();
    }
  });

  it('keeps the other preview jobs when one getJob call fails', async () => {
    const { fixture, http } = setup();
    http.expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'GET').flush(PROFILE);
    http.expectOne((r) => r.url.endsWith('/api/jobs')).flush(JOBS_PAGE);
    http
      .expectOne((r) => r.url.endsWith('/api/jobs/2'))
      .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
    http.expectOne((r) => r.url.endsWith('/api/jobs/1')).flush(JOB_DETAIL_ACME);
    http.expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate')).flush(AI_ESTIMATE);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    // Globex's getJob failed; Acme's succeeded and must still render in the preview.
    expect(el.textContent).toContain('Acme');
    expect(el.textContent).not.toContain('Globex');
  });

  it('renders the required toggle ON and its threshold control when config.required is true', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const requiredToggle = el.querySelector('#role_match-required') as HTMLInputElement;
    expect(requiredToggle).toBeTruthy();
    expect(requiredToggle.checked).toBe(true);

    const threshold = el.querySelector('#role_match-min-raw') as HTMLInputElement;
    expect(threshold).toBeTruthy();
    expect(threshold.value).toBe('60');

    // A dimension not marked required renders the toggle OFF with no threshold control.
    const locationToggle = el.querySelector('#location-required') as HTMLInputElement;
    expect(locationToggle.checked).toBe(false);
    expect(el.querySelector('#location-min-raw')).toBeNull();
  });

  it('toggling Required on and saving sends that dimension\'s config.required and min_raw, preserving other config keys', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const locationToggle = el.querySelector('#location-required') as HTMLInputElement;
    expect(locationToggle).toBeTruthy();
    locationToggle.checked = true;
    locationToggle.dispatchEvent(new Event('change'));
    await fixture.whenStable();

    // Turning it on reveals the threshold control, defaulted to 50.
    const threshold = el.querySelector('#location-min-raw') as HTMLInputElement;
    expect(threshold).toBeTruthy();
    expect(threshold.value).toBe('50');

    const saveButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Save');
    saveButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/scoring/profile') && r.method === 'PUT');
    const location = req.request.body.dimensions.find((d: { key: string }) => d.key === 'location');
    expect(location.config.required).toBe(true);
    expect(location.config.min_raw).toBe(50);
    // Existing config keys survive the merge.
    expect(location.config.remote_ok).toBe(true);
    expect(location.config.preferred).toEqual([]);
    expect(location.config.acceptable).toEqual([]);
    req.flush(PROFILE);
    await Promise.resolve();
    await Promise.resolve();
    http.expectOne((r) => r.url.endsWith('/api/scoring/ai/estimate')).flush(AI_ESTIMATE);
    await fixture.whenStable();
  });

  it('shows an inline hint about the required-dimension gate', async () => {
    const { fixture, http } = setup();
    await flushInitialLoad(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('capped below 60');
  });
});
