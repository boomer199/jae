/** Unit tests for MaterialsPanelComponent — the three cost-gated actions (résumé/cover
 * letter/Q&A), the estimate→cost-confirm→run→poll flow, download/copy on the resulting
 * materials, and the newest-first history list. */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MaterialsPanelComponent } from './materials-panel.component';
import { MaterialsService } from '../../api/services/materials.service';
import { ApplicationMaterialsService } from '../../api/services/application-materials.service';
import { PreparedMaterial } from '../../api/models/prepared-material';

function setup(applicationId: number | null = 5, materials: PreparedMaterial[] = []) {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
  });
  const materialsApi = TestBed.inject(MaterialsService);
  const appMaterialsApi = TestBed.inject(ApplicationMaterialsService);
  const listSpy = vi.spyOn(appMaterialsApi, 'listApplicationMaterials').mockReturnValue(of(materials));
  const estimateSpy = vi.spyOn(materialsApi, 'getMaterialsEstimate');
  const runSpy = vi.spyOn(appMaterialsApi, 'runMaterials');
  const progressSpy = vi.spyOn(materialsApi, 'getMaterialsRunProgress');
  const downloadDocxSpy = vi.spyOn(materialsApi, 'downloadMaterial');
  const fixture = TestBed.createComponent(MaterialsPanelComponent);
  fixture.componentRef.setInput('applicationId', applicationId);
  fixture.detectChanges();
  return { fixture, listSpy, estimateSpy, runSpy, progressSpy, downloadDocxSpy };
}

function buttons(el: HTMLElement): HTMLButtonElement[] {
  return Array.from(el.querySelectorAll('button'));
}

function findButton(el: HTMLElement, label: string): HTMLButtonElement {
  const btn = buttons(el).find((b) => b.textContent?.trim() === label);
  if (!btn) throw new Error(`no button "${label}"`);
  return btn;
}

describe('MaterialsPanelComponent', () => {
  it('renders the three actions', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(findButton(el, 'Generate résumé')).toBeTruthy();
    expect(findButton(el, 'Generate cover letter')).toBeTruthy();
    expect(findButton(el, 'Answer a question')).toBeTruthy();
  });

  it('lists existing materials newest-first', async () => {
    const older: PreparedMaterial = {
      id: 1,
      application_id: 5,
      kind: 'cover_letter',
      content: { text: 'Older letter' },
      status: 'ok',
      generated_at: '2026-07-01T00:00:00Z',
    };
    const newer: PreparedMaterial = {
      id: 2,
      application_id: 5,
      kind: 'tailored_resume',
      content: {},
      status: 'ok',
      generated_at: '2026-07-15T00:00:00Z',
    };
    const { fixture } = setup(5, [older, newer]);
    await fixture.whenStable();
    fixture.detectChanges();

    const rows = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('[aria-label="Materials"] > *'));
    expect(rows.length).toBe(2);
    expect(rows[0].textContent).toContain('Tailored résumé');
    expect(rows[1].textContent).toContain('Cover letter');
  });

  it('downloads a résumé as DOCX (no PDF) and shows the per-bullet before/after diff', async () => {
    const material: PreparedMaterial = {
      id: 3,
      application_id: 5,
      kind: 'tailored_resume',
      content: {
        bullet_map: [{ index: 2, before: 'Delivered features full-stack', after: 'Built full-stack features' }],
      },
      status: 'ok',
      generated_at: '2026-07-15T00:00:00Z',
    };
    const { fixture, downloadDocxSpy } = setup(5, [material]);
    downloadDocxSpy.mockReturnValue(of(new Blob(['docx bytes'], { type: 'application/vnd.docx' })));
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-url');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    // The diff renders both the old and new bullet text; no PDF button exists.
    expect(el.textContent).toContain('Delivered features full-stack');
    expect(el.textContent).toContain('Built full-stack features');
    expect(el.textContent).toContain('1 bullet tailored');
    expect(buttons(el).some((b) => b.textContent?.trim() === 'Download PDF')).toBe(false);

    findButton(el, 'Download DOCX').dispatchEvent(new Event('click'));
    expect(downloadDocxSpy).toHaveBeenCalledWith({ material_id: 3 });
  });

  it('shows the "N of M sentences kept" grounding note for cover_letter/qa results', async () => {
    const letterMaterial: PreparedMaterial = {
      id: 4,
      application_id: 5,
      kind: 'cover_letter',
      content: { text: 'Body text.', kept: 3, dropped: 2 },
      status: 'ok',
      generated_at: '2026-07-15T00:00:00Z',
    };
    const { fixture } = setup(5, [letterMaterial]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('3 of 5 sentences kept — 2 cut as unsupported');
  });

  it('omits the sentence-match note for a tailored_resume result', async () => {
    const resumeMaterial: PreparedMaterial = {
      id: 5,
      application_id: 5,
      kind: 'tailored_resume',
      content: { bullet_map: [] },
      status: 'ok',
      generated_at: '2026-07-15T00:00:00Z',
    };
    const { fixture } = setup(5, [resumeMaterial]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).not.toContain('sentences matched');
  });

  it('Generate résumé requests the estimate, opens cost-confirm, and confirm starts + polls the run', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, estimateSpy, runSpy, progressSpy, listSpy } = setup();
      estimateSpy.mockReturnValue(of({ kind: 'tailored_resume', model: 'claude-sonnet-5', est_cost_usd: 0.08 }));
      runSpy.mockReturnValue(of({ token: 'tok1' }));
      progressSpy.mockReturnValue(of({ status: 'done', stage: 'done', material_id: 9 }));
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      findButton(el(), 'Generate résumé').dispatchEvent(new Event('click'));
      fixture.detectChanges();

      expect(estimateSpy).toHaveBeenCalledWith({ kind: 'tailored_resume' });
      expect(el().textContent).toContain('Generate ≈1 on claude-sonnet-5, est $0.08 — runs on your key.');

      findButton(el(), 'Confirm').dispatchEvent(new Event('click'));
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      expect(runSpy).toHaveBeenCalledWith({ application_id: 5, body: { kind: 'tailored_resume' } });
      expect(el().querySelector('[role="alertdialog"]')).toBeNull();
      expect(el().textContent).toContain('done');
      expect(listSpy).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('surfaces "Add your Anthropic key in Settings" when the run 422s', async () => {
    const { fixture, estimateSpy, runSpy } = setup();
    estimateSpy.mockReturnValue(of({ kind: 'cover_letter', model: 'claude-sonnet-5', est_cost_usd: 0.05 }));
    runSpy.mockReturnValue(
      throwError(
        () => new HttpErrorResponse({ status: 422, error: { message: 'Add your Anthropic key in Settings.' } }),
      ),
    );
    fixture.detectChanges();

    const el = () => fixture.nativeElement as HTMLElement;
    findButton(el(), 'Generate cover letter').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    findButton(el(), 'Confirm').dispatchEvent(new Event('click'));
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el().textContent).toContain('Add your Anthropic key in Settings.');
    expect(el().querySelector('[role="alertdialog"]')).toBeNull();
  });

  it('Answer a question opens a text box; on done the answer shows with a Copy button', async () => {
    vi.useFakeTimers();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    try {
      const { fixture, estimateSpy, runSpy, progressSpy, listSpy } = setup();
      estimateSpy.mockReturnValue(of({ kind: 'qa', model: 'claude-sonnet-5', est_cost_usd: 0.02 }));
      runSpy.mockReturnValue(of({ token: 'tok-qa' }));
      progressSpy.mockReturnValue(of({ status: 'done', stage: 'done', material_id: 11 }));
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      findButton(el(), 'Answer a question').dispatchEvent(new Event('click'));
      fixture.detectChanges();

      const textarea = el().querySelector('textarea[aria-label="Question"]') as HTMLTextAreaElement;
      expect(textarea).toBeTruthy();
      textarea.value = 'Why do you want to work here?';
      textarea.dispatchEvent(new Event('input'));
      fixture.detectChanges();

      findButton(el(), 'Get answer').dispatchEvent(new Event('click'));
      fixture.detectChanges();

      expect(estimateSpy).toHaveBeenCalledWith({ kind: 'qa' });
      findButton(el(), 'Confirm').dispatchEvent(new Event('click'));
      // The post-"done" reload calls listApplicationMaterials again; queue the answer for that
      // second call before advancing the fake timer that drives the whole run+poll flow.
      listSpy.mockReturnValue(
        of([
          {
            id: 11,
            application_id: 5,
            kind: 'qa',
            question: 'Why do you want to work here?',
            content: { text: 'Because the mission resonates with me.' },
            status: 'ok',
            generated_at: '2026-07-20T00:00:00Z',
          },
        ]),
      );
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      expect(runSpy).toHaveBeenCalledWith({
        application_id: 5,
        body: { kind: 'qa', question: 'Why do you want to work here?' },
      });
      expect(el().textContent).toContain('Because the mission resonates with me.');
      const copyButton = findButton(el(), 'Copy');
      copyButton.dispatchEvent(new Event('click'));
      expect(writeText).toHaveBeenCalledWith('Because the mission resonates with me.');
    } finally {
      vi.useRealTimers();
    }
  });

  it('surfaces a generic error when the run progress reports status: error', async () => {
    vi.useFakeTimers();
    try {
      const { fixture, estimateSpy, runSpy, progressSpy } = setup();
      estimateSpy.mockReturnValue(of({ kind: 'cover_letter', model: 'claude-sonnet-5', est_cost_usd: 0.05 }));
      runSpy.mockReturnValue(of({ token: 'tok-fail' }));
      progressSpy.mockReturnValue(of({ status: 'error', stage: 'generating', material_id: null }));
      fixture.detectChanges();

      const el = () => fixture.nativeElement as HTMLElement;
      findButton(el(), 'Generate cover letter').dispatchEvent(new Event('click'));
      fixture.detectChanges();
      findButton(el(), 'Confirm').dispatchEvent(new Event('click'));
      await vi.advanceTimersByTimeAsync(0);
      fixture.detectChanges();

      expect(el().textContent).toContain('Generation failed');
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows a Settings → Application materials link when the run 422s with the no-résumé message', async () => {
    const { fixture, estimateSpy, runSpy } = setup();
    estimateSpy.mockReturnValue(of({ kind: 'tailored_resume', model: 'claude-sonnet-5', est_cost_usd: 0.08 }));
    runSpy.mockReturnValue(
      throwError(
        () => new HttpErrorResponse({ status: 422, error: { message: 'Upload a base résumé first.' } }),
      ),
    );
    fixture.detectChanges();

    const el = () => fixture.nativeElement as HTMLElement;
    findButton(el(), 'Generate résumé').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    findButton(el(), 'Confirm').dispatchEvent(new Event('click'));
    await fixture.whenStable();
    fixture.detectChanges();

    const link = el().querySelector('a[href="/settings/materials"]');
    expect(link).toBeTruthy();
    expect(el().textContent).toContain('Settings → Application materials');
  });

  it('shows an error and never calls run when applicationId cannot be resolved', async () => {
    const { fixture, estimateSpy, runSpy } = setup(null);
    estimateSpy.mockReturnValue(of({ kind: 'tailored_resume', model: 'claude-sonnet-5', est_cost_usd: 0.08 }));
    fixture.detectChanges();

    const el = () => fixture.nativeElement as HTMLElement;
    findButton(el(), 'Generate résumé').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    findButton(el(), 'Confirm').dispatchEvent(new Event('click'));
    await fixture.whenStable();
    fixture.detectChanges();

    expect(runSpy).not.toHaveBeenCalled();
    expect(el().textContent).toMatch(/could not resolve an application/i);
  });
});
