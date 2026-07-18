/** Unit test for InboxComponent — verifies discovered jobs render from GET /api/jobs. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { InboxComponent } from './inbox.component';

describe('InboxComponent', () => {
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
});
