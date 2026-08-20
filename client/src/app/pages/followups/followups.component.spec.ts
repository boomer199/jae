/** Unit tests for FollowUpsComponent — the due/pending follow-ups list, the cost-confirm-gated
 * batch AI draft run + progress-poll flow (incl. the no-key 422 path), the editable draft
 * (subject/body) with Mark done/Dismiss, Copy, and manual "Add follow-up". */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { FollowUpsComponent } from './followups.component';

const FOLLOW_UP_PENDING = {
  id: 1,
  application_id: 42,
  kind: 'nudge',
  title: 'Application nudge',
  due_at: '2026-07-10T00:00:00Z',
  status: 'pending',
  draft_subject: '',
  draft_body: '',
  drafted_at: null,
  application: { company: 'NVIDIA', title: 'SWE Intern' },
};

const APPLICATIONS = [
  { id: 42, job: { id: 200, company: 'NVIDIA', title: 'SWE Intern' }, stage: { id: 1, display_name: 'Applied' } },
];

function setup() {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(FollowUpsComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushFollowUps(http: HttpTestingController, followUps: unknown[] = [FOLLOW_UP_PENDING]) {
  http.expectOne((r) => r.url.endsWith('/api/followups') && r.method === 'GET').flush(followUps);
}

function flushInitialLoad(http: HttpTestingController, followUps: unknown[] = [FOLLOW_UP_PENDING]) {
  flushFollowUps(http, followUps);
  http.expectOne((r) => r.url.endsWith('/api/applications') && r.method === 'GET').flush(APPLICATIONS);
}

describe('FollowUpsComponent', () => {
  it('renders the pending follow-ups list: company, title, due, kind tag, link to application', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Application nudge');
    expect(el.textContent).toContain('NVIDIA');
    expect(el.textContent).toContain('SWE Intern');
    expect(el.textContent).toContain('Due');
    // The redundant "pending" status is decluttered away; the kind renders as a tag.
    expect(el.querySelector('jae-tag')?.textContent).toContain('nudge');
    const link = el.querySelector('a[href="/applications/42"]');
    expect(link).toBeTruthy();
  });

  it('shows an empty state when there are no pending follow-ups', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain("You're all caught up");
  });

  it('Draft due follow-ups estimates, shows the cost-confirm dialog, confirms, runs, and polls to done', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http } = setup();
      flushInitialLoad(http);
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      const draftButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Draft due follow-ups');
      expect(draftButton).toBeTruthy();
      draftButton?.dispatchEvent(new Event('click'));

      http
        .expectOne((r) => r.url.endsWith('/api/followups/draft/estimate'))
        .flush({ eligible: 2, capped: 2, model: 'claude-sonnet-5', est_cost_usd: 0.12 });
      fixture.detectChanges();

      expect(el().textContent).toContain('Draft ≈2 on claude-sonnet-5, est $0.12 — runs on your key.');

      const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
      expect(confirmButton).toBeTruthy();
      confirmButton?.dispatchEvent(new Event('click'));

      const runReq = http.expectOne((r) => r.url.endsWith('/api/followups/draft/run') && r.method === 'POST');
      expect(runReq.request.body).toEqual({ expected_count: 2 });
      runReq.flush({ token: 'tok1' });
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      http
        .expectOne((r) => r.url.endsWith('/api/followups/draft/run/tok1'))
        .flush({ status: 'done', done: 2, total: 2, stage: 'done', drafted: 2 });
      fixture.detectChanges();

      expect(el().querySelector('[role="alertdialog"]')).toBeNull();
      expect(el().textContent).toContain('done');

      flushFollowUps(http, [FOLLOW_UP_PENDING]);
      fixture.detectChanges();
    } finally {
      vi.useRealTimers();
    }
  });

  it('surfaces "Add your Anthropic key in Settings" on a 422 instead of running', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = () => fixture.nativeElement as HTMLElement;
    const draftButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Draft due follow-ups');
    draftButton?.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/followups/draft/estimate'))
      .flush({ eligible: 1, capped: 1, model: 'claude-sonnet-5', est_cost_usd: 0.05 });
    fixture.detectChanges();

    const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
    confirmButton?.dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/followups/draft/run') && r.method === 'POST')
      .flush({ message: 'Add your Anthropic key in Settings.' }, { status: 422, statusText: 'Unprocessable Entity' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el().textContent).toContain('Add your Anthropic key in Settings');
    expect(el().querySelector('[role="alertdialog"]')).toBeNull();
  });

  it('editing the draft and clicking Mark done calls updateFollowUp with the edited draft + status', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const subjectInput = el.querySelector('input[aria-label="Draft subject"]') as HTMLInputElement;
    expect(subjectInput).toBeTruthy();
    subjectInput.value = 'Following up on my application';
    subjectInput.dispatchEvent(new Event('input'));

    const bodyTextarea = el.querySelector('textarea[aria-label="Draft body"]') as HTMLTextAreaElement;
    expect(bodyTextarea).toBeTruthy();
    bodyTextarea.value = 'Hi there, just checking in.';
    bodyTextarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    const markDoneButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Mark done');
    expect(markDoneButton).toBeTruthy();
    markDoneButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/followups/1') && r.method === 'PATCH');
    expect(req.request.body).toEqual({
      status: 'done',
      draft_subject: 'Following up on my application',
      draft_body: 'Hi there, just checking in.',
    });
    req.flush({ ...FOLLOW_UP_PENDING, status: 'done' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).not.toContain('Application nudge');
  });

  it('Dismiss calls updateFollowUp with status dismissed', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const dismissButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Dismiss');
    dismissButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/followups/1') && r.method === 'PATCH');
    expect(req.request.body.status).toBe('dismissed');
    req.flush({ ...FOLLOW_UP_PENDING, status: 'dismissed' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).not.toContain('Application nudge');
  });

  it('Copy writes the subject and body to the clipboard', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    const { fixture, http } = setup();
    flushInitialLoad(http, [{ ...FOLLOW_UP_PENDING, draft_subject: 'Hi', draft_body: 'Body text' }]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const copyButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Copy');
    copyButton?.dispatchEvent(new Event('click'));

    expect(writeText).toHaveBeenCalledWith(expect.stringContaining('Hi'));
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining('Body text'));
  });

  it('manual Add follow-up calls createFollowUp for the selected application', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const appSelect = el.querySelector('select[aria-label="Application"]') as HTMLSelectElement;
    expect(appSelect).toBeTruthy();
    appSelect.value = '42';
    appSelect.dispatchEvent(new Event('change'));

    const titleField = el.querySelector('input[aria-label="Title"]') as HTMLInputElement;
    expect(titleField).toBeTruthy();
    titleField.value = 'Call recruiter';
    titleField.dispatchEvent(new Event('input'));

    const dateInput = el.querySelector('input[type="date"]') as HTMLInputElement;
    expect(dateInput).toBeTruthy();
    dateInput.value = '2026-08-01';
    dateInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    const addButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Add follow-up');
    expect(addButton).toBeTruthy();
    addButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/applications/42/followups') && r.method === 'POST');
    expect(req.request.body.title).toBe('Call recruiter');
    expect(req.request.body.kind).toBe('nudge');
    req.flush({ id: 5, application_id: 42, title: 'Call recruiter', due_at: '2026-08-01T00:00:00Z', kind: 'nudge', status: 'pending' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Call recruiter');
  });
});
