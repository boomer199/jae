/** Unit test for SourcesComponent — verifies tier grouping, collapsible sections, and the run action. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { SourcesComponent } from './sources.component';
import { Source } from '../../api/models/source';

function setUp(sources: Source[]) {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(SourcesComponent);
  fixture.detectChanges();
  const http = TestBed.inject(HttpTestingController);
  http.expectOne((r) => r.url.endsWith('/api/sources')).flush(sources);
  http.expectOne((r) => r.url.endsWith('/api/discovery/runs')).flush([]);
  return { fixture, http };
}

function tierHeader(fixture: { nativeElement: unknown }, tier: string): HTMLButtonElement {
  const el = fixture.nativeElement as HTMLElement;
  const header = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes(tier));
  if (!header) throw new Error(`no header button found for tier "${tier}"`);
  return header as HTMLButtonElement;
}

describe('SourcesComponent', () => {
  it('groups sources by tier and shows a Run discovery action', async () => {
    const { fixture } = setUp([
      {
        id: 1,
        key: 'stripe',
        source_type: 'greenhouse',
        is_active: true,
        last_status: 'ok',
        last_run_at: null,
        latest: { fetched: 41, new: 3, dupes: 38, errors: 0 },
        is_global: true,
      },
    ]);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Standard ATS');
    expect(text).toContain('Run discovery');
  });

  it('collapses tier groups by default, hiding source rows', async () => {
    const { fixture } = setUp([
      {
        id: 1,
        key: 'stripe',
        source_type: 'greenhouse',
        is_active: true,
        last_status: 'ok',
        last_run_at: null,
        latest: { fetched: 41, new: 3, dupes: 38, errors: 0 },
        is_global: true,
      },
    ]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('jae-source-row')).toBeNull();
    expect(tierHeader(fixture, 'Standard ATS').getAttribute('aria-expanded')).toBe('false');
  });

  it('expands a tier on header click, revealing rows, and re-collapses on a second click', async () => {
    const { fixture } = setUp([
      {
        id: 1,
        key: 'stripe',
        source_type: 'greenhouse',
        is_active: true,
        last_status: 'ok',
        last_run_at: null,
        latest: { fetched: 41, new: 3, dupes: 38, errors: 0 },
        is_global: true,
      },
    ]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const header = tierHeader(fixture, 'Standard ATS');

    header.click();
    fixture.detectChanges();
    expect(el.querySelector('jae-source-row')).not.toBeNull();
    expect(el.textContent).toContain('stripe');
    expect(header.getAttribute('aria-expanded')).toBe('true');

    header.click();
    fixture.detectChanges();
    expect(el.querySelector('jae-source-row')).toBeNull();
    expect(header.getAttribute('aria-expanded')).toBe('false');
  });

  it('shows a per-tier source count in the collapsed header', async () => {
    const { fixture } = setUp([
      {
        id: 1,
        key: 'stripe',
        source_type: 'greenhouse',
        is_active: true,
        last_status: 'ok',
        last_run_at: null,
        latest: { fetched: 41, new: 3, dupes: 38, errors: 0 },
        is_global: true,
      },
      {
        id: 2,
        key: 'anthropic',
        source_type: 'lever',
        is_active: true,
        last_status: 'error',
        last_run_at: null,
        latest: { fetched: 5, new: 0, dupes: 0, errors: 5 },
        is_global: true,
      },
    ]);
    await fixture.whenStable();
    fixture.detectChanges();
    const header = tierHeader(fixture, 'Standard ATS');
    expect(header.textContent).toContain('2 sources');
  });

  it('expands independently per tier', async () => {
    const { fixture } = setUp([
      {
        id: 1,
        key: 'stripe',
        source_type: 'greenhouse',
        is_active: true,
        last_status: 'ok',
        last_run_at: null,
        latest: { fetched: 41, new: 3, dupes: 38, errors: 0 },
        is_global: true,
      },
      {
        id: 2,
        key: 'notion-vc',
        source_type: 'vc_board',
        is_active: true,
        last_status: 'ok',
        last_run_at: null,
        latest: { fetched: 5, new: 1, dupes: 4, errors: 0 },
        is_global: true,
      },
    ]);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;

    tierHeader(fixture, 'Standard ATS').click();
    fixture.detectChanges();

    expect(el.querySelector('jae-source-row')).not.toBeNull();
    expect(el.textContent).not.toContain('notion-vc');
  });
});
