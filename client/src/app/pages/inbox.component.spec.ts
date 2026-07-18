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
});
