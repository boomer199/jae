/** Unit tests for JobDetailComponent — verifies the posting, per-dimension breakdown, AI output,
 * and the empty states rendered when a job is unscored or deterministically-but-not-AI-scored. */
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { JobDetailComponent } from './job-detail.component';

function setup(id: string) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([{ path: '**', children: [] }]),
      provideHttpClient(),
      provideHttpClientTesting(),
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({ id }) } } },
    ],
  });
  const fixture = TestBed.createComponent(JobDetailComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

describe('JobDetailComponent', () => {
  it('renders the posting, the deterministic breakdown, and the AI assessment', async () => {
    const { fixture, http } = setup('42');
    http.expectOne((r) => r.url.endsWith('/api/jobs/42')).flush({
      id: 42,
      company: 'NVIDIA',
      title: 'SWE Intern — Systems',
      location: 'Santa Clara, CA',
      source_key: 'workday',
      description: 'Build low-level systems software.',
      apply_url: 'https://example.com/apply/42',
      deterministic_score: 82,
      deterministic_breakdown: {
        role_match: { raw: 90, weight: 20 },
        location: { raw: 70, weight: 12 },
      },
      ai_score: 75,
      ai_explanation: 'Strong systems fit.',
      ai_strengths: ['Matches core skills'],
      ai_concerns: ['Onsite only'],
      ai_flags: [],
    });
    await fixture.whenStable();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('SWE Intern — Systems');
    expect(text).toContain('Build low-level systems software.');
    expect(text).toContain('Role match');
    expect(text).toContain('raw 90');
    expect(text).toContain('82');
    expect(text).toContain('Strong systems fit.');
    expect(text).toContain('Matches core skills');
    expect(text).toContain('Onsite only');
  });

  it('shows empty states when the job is unscored', async () => {
    const { fixture, http } = setup('7');
    http.expectOne((r) => r.url.endsWith('/api/jobs/7')).flush({
      id: 7,
      company: 'Acme',
      title: 'Platform Engineer',
      location: 'Remote',
      source_key: 'lever',
      description: 'Own the platform.',
      deterministic_score: null,
      deterministic_breakdown: null,
      ai_score: null,
      ai_explanation: null,
    });
    await fixture.whenStable();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Not yet scored');
    expect(text).toContain('Not yet AI-scored.');
  });

  it('shows a not-found empty state on a 404', async () => {
    const { fixture, http } = setup('999');
    http.expectOne((r) => r.url.endsWith('/api/jobs/999')).flush(null, { status: 404, statusText: 'Not Found' });
    await fixture.whenStable();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Job not found');
  });
});
