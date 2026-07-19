/** Unit test for InboxComponent — verifies discovered jobs render from GET /api/jobs, score
 * badges by band, and that clicking a row navigates to the read-only job detail. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter, Router } from '@angular/router';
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
});
