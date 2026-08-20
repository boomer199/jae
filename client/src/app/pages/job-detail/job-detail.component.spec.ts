/** Unit tests for JobDetailComponent — verifies the posting, per-dimension breakdown, AI output,
 * the empty states rendered when a job is unscored or deterministically-but-not-AI-scored, the
 * favorite/star toggle (addFavorite/deleteFavorite via FavoritesStoreService), and the materials
 * panel's auto-track-then-generate flow for an untracked job vs. running directly when tracked. */
import { vi } from 'vitest';
import { of } from 'rxjs';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { JobDetailComponent, companyLevelsFyiUrl } from './job-detail.component';
import { TriageService } from '../../api/services/triage.service';
import { ApplicationsService } from '../../api/services/applications.service';
import { MaterialsService } from '../../api/services/materials.service';
import { ApplicationMaterialsService } from '../../api/services/application-materials.service';

function setup(id: string) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([{ path: '**', children: [] }]),
      provideHttpClient(),
      provideHttpClientTesting(),
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({ id }) } } },
    ],
  });
  const triageApi = TestBed.inject(TriageService);
  const applicationsApi = TestBed.inject(ApplicationsService);
  const materialsApi = TestBed.inject(MaterialsService);
  const appMaterialsApi = TestBed.inject(ApplicationMaterialsService);
  const trackJobSpy = vi.spyOn(triageApi, 'trackJob');
  const listApplicationsSpy = vi.spyOn(applicationsApi, 'listApplications').mockReturnValue(of([]));
  const listMaterialsSpy = vi.spyOn(appMaterialsApi, 'listApplicationMaterials').mockReturnValue(of([]));
  const estimateSpy = vi.spyOn(materialsApi, 'getMaterialsEstimate');
  const runMaterialsSpy = vi.spyOn(appMaterialsApi, 'runMaterials');
  const progressSpy = vi.spyOn(materialsApi, 'getMaterialsRunProgress');
  const fixture = TestBed.createComponent(JobDetailComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return {
    fixture,
    http,
    trackJobSpy,
    listApplicationsSpy,
    listMaterialsSpy,
    estimateSpy,
    runMaterialsSpy,
    progressSpy,
  };
}

function flushFavorites(http: HttpTestingController, favorites: unknown[] = []) {
  http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET').flush(favorites);
}

function findStar(el: HTMLElement): HTMLButtonElement {
  const star = Array.from(el.querySelectorAll('button')).find((b) => /favorite/i.test(b.getAttribute('aria-label') || ''));
  if (!star) throw new Error('no star button found');
  return star as HTMLButtonElement;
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

  it('shows an outline star for a non-favorited company, and clicking it calls addFavorite', async () => {
    const { fixture, http } = setup('42');
    http.expectOne((r) => r.url.endsWith('/api/jobs/42')).flush({
      id: 42,
      company: 'NVIDIA',
      title: 'SWE Intern — Systems',
      location: 'Santa Clara, CA',
      source_key: 'workday',
      description: 'Build low-level systems software.',
    });
    flushFavorites(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const star = findStar(el);
    expect(star.getAttribute('aria-label')).toBe('Favorite NVIDIA');
    expect(star.getAttribute('aria-pressed')).toBe('false');

    star.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    const req = http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'POST');
    expect(req.request.body).toEqual({ company: 'NVIDIA' });
    req.flush({ id: 3, company: 'NVIDIA', job_source_id: null });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(findStar(el).getAttribute('aria-label')).toBe('Unfavorite NVIDIA');
  });

  it('shows a filled star for an already-favorited company, and clicking it calls deleteFavorite', async () => {
    const { fixture, http } = setup('42');
    http.expectOne((r) => r.url.endsWith('/api/jobs/42')).flush({
      id: 42,
      company: 'NVIDIA',
      title: 'SWE Intern — Systems',
      location: 'Santa Clara, CA',
      source_key: 'workday',
      description: 'Build low-level systems software.',
    });
    flushFavorites(http, [{ id: 8, company: 'NVIDIA', job_source_id: null }]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const star = findStar(el);
    expect(star.getAttribute('aria-label')).toBe('Unfavorite NVIDIA');
    expect(star.getAttribute('aria-pressed')).toBe('true');

    star.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    http.expectOne((r) => r.url.endsWith('/api/favorites/8') && r.method === 'DELETE').flush(null);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(findStar(el).getAttribute('aria-label')).toBe('Favorite NVIDIA');
  });

  it('on an untracked job, Generate calls trackJob then runs materials with the returned application id', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http, trackJobSpy, listApplicationsSpy, estimateSpy, runMaterialsSpy, progressSpy } =
        setup('42');
      http.expectOne((r) => r.url.endsWith('/api/jobs/42')).flush({
        id: 42,
        company: 'NVIDIA',
        title: 'SWE Intern — Systems',
        location: 'Santa Clara, CA',
        source_key: 'workday',
        description: 'Build low-level systems software.',
        review_status: 'new',
      });
      flushFavorites(http, []);
      trackJobSpy.mockReturnValue(of({ id: 900, job_id: 42, stage_id: 1 }));
      estimateSpy.mockReturnValue(of({ kind: 'tailored_resume', model: 'claude-sonnet-5', est_cost_usd: 0.08 }));
      runMaterialsSpy.mockReturnValue(of({ token: 'tok1' }));
      progressSpy.mockReturnValue(of({ status: 'done', stage: 'done', material_id: 5 }));
      fixture.detectChanges();

      // Not already tracked: no eager applications lookup.
      expect(listApplicationsSpy).not.toHaveBeenCalled();
      expect(fixture.nativeElement.textContent).not.toContain('Tracked ✓');

      const el = () => fixture.nativeElement as HTMLElement;
      const genButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Generate résumé');
      genButton?.dispatchEvent(new Event('click'));
      fixture.detectChanges();

      const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
      confirmButton?.dispatchEvent(new Event('click'));
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      expect(trackJobSpy).toHaveBeenCalledWith({ job_id: 42 });
      expect(runMaterialsSpy).toHaveBeenCalledWith({ application_id: 900, body: { kind: 'tailored_resume' } });
      expect(el().textContent).toContain('Tracked ✓');
    } finally {
      vi.useRealTimers();
    }
  });

  it('on an already-tracked job, Generate runs directly without calling trackJob', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, http, trackJobSpy, listApplicationsSpy, estimateSpy, runMaterialsSpy, progressSpy } =
        setup('42');
      // Configure the applications lookup BEFORE flushing the job GET: the job's next handler
      // synchronously fires this lookup (review_status: 'tracked'), so the mock must be in place first.
      listApplicationsSpy.mockReturnValue(
        of([{ id: 900, job: { id: 42, company: 'NVIDIA', title: 'SWE Intern — Systems' }, stage: { id: 1, display_name: 'Applied' } }]),
      );
      http.expectOne((r) => r.url.endsWith('/api/jobs/42')).flush({
        id: 42,
        company: 'NVIDIA',
        title: 'SWE Intern — Systems',
        location: 'Santa Clara, CA',
        source_key: 'workday',
        description: 'Build low-level systems software.',
        review_status: 'tracked',
      });
      flushFavorites(http, []);
      estimateSpy.mockReturnValue(of({ kind: 'tailored_resume', model: 'claude-sonnet-5', est_cost_usd: 0.08 }));
      runMaterialsSpy.mockReturnValue(of({ token: 'tok1' }));
      progressSpy.mockReturnValue(of({ status: 'done', stage: 'done', material_id: 5 }));
      fixture.detectChanges();

      expect(listApplicationsSpy).toHaveBeenCalled();
      expect(fixture.nativeElement.textContent).not.toContain('Tracked ✓');

      const el = () => fixture.nativeElement as HTMLElement;
      const genButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Generate résumé');
      genButton?.dispatchEvent(new Event('click'));
      fixture.detectChanges();

      const confirmButton = Array.from(el().querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Confirm');
      confirmButton?.dispatchEvent(new Event('click'));
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      expect(trackJobSpy).not.toHaveBeenCalled();
      expect(runMaterialsSpy).toHaveBeenCalledWith({ application_id: 900, body: { kind: 'tailored_resume' } });
      // This page never auto-tracked it -- it was already tracked -- so no "Tracked ✓" note.
      expect(el().textContent).not.toContain('Tracked ✓');
    } finally {
      vi.useRealTimers();
    }
  });

  it('renders a levels.fyi compensation link derived from the company name', async () => {
    const { fixture, http } = setup('42');
    http.expectOne((r) => r.url.endsWith('/api/jobs/42')).flush({
      id: 42,
      company: 'NVIDIA',
      title: 'SWE Intern — Systems',
      location: 'Santa Clara, CA',
      source_key: 'workday',
      description: 'Build low-level systems software.',
    });
    flushFavorites(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const payLink = Array.from(el.querySelectorAll('a')).find((a) => /levels\.fyi/i.test(a.textContent ?? ''));
    expect(payLink).toBeTruthy();
    expect(payLink?.getAttribute('href')).toBe('https://www.levels.fyi/companies/nvidia/salaries');
    expect(payLink?.getAttribute('target')).toBe('_blank');
    expect(payLink?.getAttribute('rel')).toContain('noopener');
  });
});

describe('companyLevelsFyiUrl', () => {
  it('slugifies a single-word company', () => {
    expect(companyLevelsFyiUrl('Google')).toBe('https://www.levels.fyi/companies/google/salaries');
  });

  it('lowercases and hyphenates internal whitespace', () => {
    expect(companyLevelsFyiUrl('Booz Allen Hamilton')).toBe(
      'https://www.levels.fyi/companies/booz-allen-hamilton/salaries',
    );
  });

  it('strips punctuation and collapses the resulting gaps', () => {
    expect(companyLevelsFyiUrl("Ben & Jerry's")).toBe('https://www.levels.fyi/companies/ben-jerrys/salaries');
    expect(companyLevelsFyiUrl('AT&T')).toBe('https://www.levels.fyi/companies/att/salaries');
  });

  it('strips diacritics', () => {
    expect(companyLevelsFyiUrl('Nestlé')).toBe('https://www.levels.fyi/companies/nestle/salaries');
  });

  it('returns null for a blank or missing company', () => {
    expect(companyLevelsFyiUrl('')).toBeNull();
    expect(companyLevelsFyiUrl('   ')).toBeNull();
    expect(companyLevelsFyiUrl('  —  ')).toBeNull();
    expect(companyLevelsFyiUrl(null)).toBeNull();
    expect(companyLevelsFyiUrl(undefined)).toBeNull();
  });
});
