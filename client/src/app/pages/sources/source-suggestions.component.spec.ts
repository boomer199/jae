/** Unit tests for SourceSuggestionsComponent — the suggest-a-source form (incl. 409/422 inline
 * errors), the my-suggestions list rendered from a flushed GET, and the admin pending-review
 * section: rendered when GET /pending succeeds, silently omitted when it 403s. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { SourceSuggestionsComponent } from './source-suggestions.component';

const MY_SUGGESTION = {
  id: 1,
  source_type: 'greenhouse',
  key: 'acme',
  label: 'Acme Corp',
  status: 'pending',
  created_at: '2026-08-01T00:00:00Z',
};

const PENDING_SUGGESTION = {
  id: 2,
  source_type: 'lever',
  key: 'globex',
  label: 'Globex',
  status: 'pending',
  created_at: '2026-08-02T00:00:00Z',
};

function setup() {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(SourceSuggestionsComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

/** Flushes the two requests SourceSuggestionsComponent always fires on construction. Pass a
 * numeric `pending` to make the /pending GET fail with that status (e.g. 403) instead. */
function flushInitial(http: HttpTestingController, mine: unknown[] = [], pending: unknown[] | number = []) {
  http.expectOne((r) => r.url.endsWith('/api/source-suggestions') && r.method === 'GET').flush(mine);
  const pendingReq = http.expectOne((r) => r.url.endsWith('/api/source-suggestions/pending') && r.method === 'GET');
  if (typeof pending === 'number') {
    pendingReq.flush({ message: 'Forbidden' }, { status: pending, statusText: 'Forbidden' });
  } else {
    pendingReq.flush(pending);
  }
}

function findButton(el: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === text);
  if (!button) throw new Error(`no button found with text "${text}"`);
  return button as HTMLButtonElement;
}

function textFieldInput(el: HTMLElement, label: string): HTMLInputElement {
  const input = Array.from(el.querySelectorAll('input')).find((i) => i.closest('label')?.textContent?.includes(label));
  if (!input) throw new Error(`no input found for label "${label}"`);
  return input as HTMLInputElement;
}

describe('SourceSuggestionsComponent', () => {
  it('submits the suggest-a-source form as a POST with {source_type, key, label}', async () => {
    const { fixture, http } = setup();
    flushInitial(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const keyInput = textFieldInput(el, 'Key / slug');
    keyInput.value = 'acme';
    keyInput.dispatchEvent(new Event('input'));

    const labelInput = textFieldInput(el, 'Company label');
    labelInput.value = 'Acme Corp';
    labelInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Suggest source').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/source-suggestions') && r.method === 'POST');
    expect(req.request.body).toEqual({ source_type: 'greenhouse', key: 'acme', label: 'Acme Corp' });
    req.flush({ id: 9, source_type: 'greenhouse', key: 'acme', label: 'Acme Corp', status: 'pending' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Suggested — pending review.');
  });

  it('shows the board-slug help matching the selected source type, updating when it changes', async () => {
    const { fixture, http } = setup();
    flushInitial(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('How to find the board slug');
    expect(el.textContent).toContain('You can only suggest ATSes JAE supports');
    // Greenhouse is the default selection.
    expect(el.textContent).toContain('boards.greenhouse.io/stripe → slug is stripe');

    const typeSelect = el.querySelector('select') as HTMLSelectElement;
    expect(typeSelect).toBeTruthy();
    typeSelect.value = 'workday';
    typeSelect.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(el.textContent).toContain('Workday sources are more complex');
    expect(el.textContent).not.toContain('boards.greenhouse.io/stripe');
  });

  it('shows an inline message on a 409 duplicate response', async () => {
    const { fixture, http } = setup();
    flushInitial(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const keyInput = textFieldInput(el, 'Key / slug');
    keyInput.value = 'acme';
    keyInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Suggest source').dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/source-suggestions') && r.method === 'POST')
      .flush({ message: 'duplicate' }, { status: 409, statusText: 'Conflict' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Already in the catalog or suggested.');
  });

  it('shows an inline message on a 422 unknown-type response', async () => {
    const { fixture, http } = setup();
    flushInitial(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const keyInput = textFieldInput(el, 'Key / slug');
    keyInput.value = 'acme';
    keyInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Suggest source').dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/source-suggestions') && r.method === 'POST')
      .flush({ message: 'unknown type' }, { status: 422, statusText: 'Unprocessable Entity' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Unknown source type.');
  });

  it('renders my suggestions from a flushed GET, with a status indicator', async () => {
    const { fixture, http } = setup();
    flushInitial(http, [MY_SUGGESTION]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('acme');
    expect(el.textContent).toContain('Acme Corp');
    expect(el.textContent).toContain('greenhouse');
    expect(el.textContent).toContain('Pending');
    const badge = Array.from(el.querySelectorAll('span')).find((s) => s.textContent?.trim() === 'Pending');
    expect(badge?.className).toContain('bg-warn');
    expect(badge?.className).not.toMatch(/rounded-full|999px/);
  });

  it('renders the pending-review admin section with Approve/Reject when /pending returns data', async () => {
    const { fixture, http } = setup();
    flushInitial(http, [], [PENDING_SUGGESTION]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Pending review');
    expect(el.textContent).toContain('globex');
    expect(findButton(el, 'Approve')).toBeTruthy();
    expect(findButton(el, 'Reject')).toBeTruthy();
  });

  it('omits the admin section entirely when /pending returns a 403', async () => {
    const { fixture, http } = setup();
    flushInitial(http, [], 403);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).not.toContain('Pending review');
  });

  it('approving a pending suggestion calls approve and refreshes the pending list', async () => {
    const { fixture, http } = setup();
    flushInitial(http, [], [PENDING_SUGGESTION]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Approve').dispatchEvent(new Event('click'));

    http
      .expectOne((r) => r.url.endsWith('/api/source-suggestions/2/approve') && r.method === 'POST')
      .flush({ ...PENDING_SUGGESTION, status: 'approved' });

    http.expectOne((r) => r.url.endsWith('/api/source-suggestions/pending') && r.method === 'GET').flush([]);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('No suggestions waiting on review.');
  });

  it('rejecting prompts for an optional note and posts it to the reject endpoint', async () => {
    const promptSpy = vi.spyOn(window, 'prompt').mockReturnValue('not a real ATS');
    const { fixture, http } = setup();
    flushInitial(http, [], [PENDING_SUGGESTION]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Reject').dispatchEvent(new Event('click'));
    expect(promptSpy).toHaveBeenCalled();

    const req = http.expectOne((r) => r.url.endsWith('/api/source-suggestions/2/reject') && r.method === 'POST');
    expect(req.request.body).toEqual({ note: 'not a real ATS' });
    req.flush({ ...PENDING_SUGGESTION, status: 'rejected', note: 'not a real ATS' });

    http.expectOne((r) => r.url.endsWith('/api/source-suggestions/pending') && r.method === 'GET').flush([]);
    await fixture.whenStable();
    fixture.detectChanges();

    promptSpy.mockRestore();
  });

  it('cancelling the reject prompt does not call the reject endpoint', async () => {
    const promptSpy = vi.spyOn(window, 'prompt').mockReturnValue(null);
    const { fixture, http } = setup();
    flushInitial(http, [], [PENDING_SUGGESTION]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Reject').dispatchEvent(new Event('click'));

    http.expectNone((r) => r.url.endsWith('/api/source-suggestions/2/reject'));
    promptSpy.mockRestore();
  });
});
