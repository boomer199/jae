/** Unit tests for RequestCompanySectionComponent — loads the user's past requests on init, submits
 * a new request with company_name (+ optional careers_url), and renders request status + reject
 * notes. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { RequestCompanySectionComponent } from './request-company.component';

const REQUESTS = [
  { id: 1, company_name: 'Acme Inc', status: 'pending' },
  { id: 2, company_name: 'Globex', status: 'rejected', note: 'No public careers page.' },
];

function fieldByLabel(root: HTMLElement, label: string): HTMLInputElement {
  const span = Array.from(root.querySelectorAll('label > span')).find(
    (s) => s.textContent?.trim() === label,
  );
  const el = span?.parentElement?.querySelector('input');
  if (!el) throw new Error(`No field found for label "${label}"`);
  return el as HTMLInputElement;
}

function setValue(el: HTMLInputElement, value: string): void {
  el.value = value;
  el.dispatchEvent(new Event('input'));
}

function setup() {
  TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
  const fixture = TestBed.createComponent(RequestCompanySectionComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushList(http: HttpTestingController, list: unknown[] = REQUESTS) {
  http
    .expectOne((r) => r.url.endsWith('/api/source-suggestions') && r.method === 'GET')
    .flush(list);
}

describe('RequestCompanySectionComponent', () => {
  it('loads and renders the user past requests with status and reject note', async () => {
    const { fixture, http } = setup();
    flushList(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Request a company');
    expect(el.textContent).toContain('Acme Inc');
    expect(el.textContent).toContain('Pending');
    expect(el.textContent).toContain('Globex');
    expect(el.textContent).toContain('Rejected');
    expect(el.textContent).toContain('No public careers page.');
  });

  it('submits a new request with company_name and careers_url', async () => {
    const { fixture, http } = setup();
    flushList(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    setValue(fieldByLabel(el, 'Company name'), 'NewCo');
    setValue(fieldByLabel(el, 'Careers page URL (optional)'), 'https://newco.com/jobs');
    (el.querySelector('.request-form button') as HTMLButtonElement).dispatchEvent(new Event('click'));

    const req = http.expectOne(
      (r) => r.url.endsWith('/api/source-suggestions') && r.method === 'POST',
    );
    expect(req.request.body.company_name).toBe('NewCo');
    expect(req.request.body.careers_url).toBe('https://newco.com/jobs');
    req.flush({ id: 3, company_name: 'NewCo', status: 'pending' });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.textContent).toContain('Request submitted.');
    expect(el.textContent).toContain('NewCo');
  });

  it('disables submit until a company name is entered', async () => {
    const { fixture, http } = setup();
    flushList(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const button = el.querySelector('.request-form button') as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    setValue(fieldByLabel(el, 'Company name'), 'NewCo');
    fixture.detectChanges();
    expect(button.disabled).toBe(false);
  });
});
