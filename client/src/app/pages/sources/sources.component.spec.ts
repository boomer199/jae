/** Unit test for SourcesComponent — verifies tier grouping, source rendering, and the run action. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { SourcesComponent } from './sources.component';

describe('SourcesComponent', () => {
  it('groups sources by tier and shows a Run discovery action', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(SourcesComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne((r) => r.url.endsWith('/api/sources')).flush([
      { id: 1, key: 'stripe', source_type: 'greenhouse', is_active: true, last_status: 'ok',
        last_run_at: null, latest: { fetched: 41, new: 3, dupes: 38, errors: 0 }, is_global: true },
    ]);
    http.expectOne((r) => r.url.endsWith('/api/discovery/runs')).flush([]);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Standard ATS');
    expect(text).toContain('stripe');
    expect(text).toContain('Run discovery');
  });
});
