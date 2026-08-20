/** Unit tests for MaterialsComponent — the materials hub: base-materials overview (base résumé
 * present/absent + cover-letter writing-samples readiness), the cross-application library grouped
 * by application with kind/status/date, résumé/cover-letter download, on-demand Q&A show/copy, and
 * the empty/error states. */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MaterialsComponent } from './materials.component';
import { MaterialsService } from '../../api/services/materials.service';
import { ApplicationMaterialsService } from '../../api/services/application-materials.service';
import { SettingsConfigService } from '../../api/services/settings-config.service';
import { MaterialsLibraryItem } from '../../api/models/materials-library-item';
import { PreparedMaterial } from '../../api/models/prepared-material';
import { WritingSample } from '../../api/models/writing-sample';

const RESUME_META = { filename: 'jane-doe.docx', uploaded_at: '2026-08-01T10:00:00Z' };

const RESUME_MATERIAL: MaterialsLibraryItem = {
  id: 1, application_id: 5, kind: 'tailored_resume', status: 'ok',
  generated_at: '2026-08-10T10:00:00Z', user_edited: false, question: null,
  company: 'Acme Corp', title: 'Backend Engineer',
};
const LETTER_MATERIAL: MaterialsLibraryItem = {
  id: 2, application_id: 5, kind: 'cover_letter', status: 'needs_review',
  generated_at: '2026-08-09T10:00:00Z', user_edited: true, question: null,
  company: 'Acme Corp', title: 'Backend Engineer',
};
const QA_MATERIAL: MaterialsLibraryItem = {
  id: 3, application_id: 7, kind: 'qa', status: 'ok',
  generated_at: '2026-08-08T10:00:00Z', user_edited: false, question: 'Why do you want to work here?',
  company: 'Globex', title: 'Data Scientist',
};

interface SetupOpts {
  resume?: typeof RESUME_META | 'none';
  samples?: WritingSample[];
  library?: MaterialsLibraryItem[] | 'error';
}

function setup(opts: SetupOpts = {}) {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([{ path: '**', children: [] }])],
  });
  const materialsApi = TestBed.inject(MaterialsService);
  const settingsApi = TestBed.inject(SettingsConfigService);
  const appMaterialsApi = TestBed.inject(ApplicationMaterialsService);

  const resume = opts.resume;
  vi.spyOn(materialsApi, 'getResume').mockReturnValue(
    resume === 'none' || resume === undefined ? throwError(() => new Error('404')) : of(resume),
  );
  vi.spyOn(settingsApi, 'listWritingSamples').mockReturnValue(of(opts.samples ?? []));
  const library = opts.library;
  const listMaterialsSpy = vi
    .spyOn(materialsApi, 'listMaterials')
    .mockReturnValue(library === 'error' ? throwError(() => new Error('boom')) : of(library ?? []));
  const downloadMaterialSpy = vi.spyOn(materialsApi, 'downloadMaterial');
  const downloadResumeSpy = vi.spyOn(materialsApi, 'downloadResume');
  const listApplicationMaterialsSpy = vi.spyOn(appMaterialsApi, 'listApplicationMaterials');

  const fixture = TestBed.createComponent(MaterialsComponent);
  fixture.detectChanges();
  return { fixture, listMaterialsSpy, downloadMaterialSpy, downloadResumeSpy, listApplicationMaterialsSpy };
}

function buttons(el: HTMLElement): HTMLButtonElement[] {
  return Array.from(el.querySelectorAll('button'));
}

/** Smallest ancestor element that contains `text` and holds a button — scopes per-row lookups. */
function rowContaining(el: HTMLElement, text: string): HTMLElement {
  const nodes = Array.from(el.querySelectorAll('div')) as HTMLElement[];
  const matches = nodes.filter((d) => d.textContent?.includes(text) && d.querySelector('button'));
  if (matches.length === 0) throw new Error(`no row with a button containing "${text}"`);
  return matches.reduce((smallest, d) => (d.textContent!.length < smallest.textContent!.length ? d : smallest));
}

function findButtonIn(container: HTMLElement, label: string): HTMLButtonElement {
  const btn = buttons(container).find((b) => b.textContent?.trim() === label);
  if (!btn) throw new Error(`no button "${label}"`);
  return btn;
}

describe('MaterialsComponent', () => {
  it('renders the base résumé with download and replace controls', async () => {
    const { fixture, downloadResumeSpy } = setup({ resume: RESUME_META });
    downloadResumeSpy.mockReturnValue(of(new Blob(['docx'], { type: 'application/vnd.docx' })));
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('jane-doe.docx');
    expect(el.querySelector('a[href="/settings/materials"]')).toBeTruthy();

    findButtonIn(rowContaining(el, 'jane-doe.docx'), 'Download').dispatchEvent(new Event('click'));
    expect(downloadResumeSpy).toHaveBeenCalledTimes(1);
  });

  it('prompts to upload a résumé when none exists, linking to settings', async () => {
    const { fixture } = setup({ resume: 'none' });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No base résumé');
    const link = el.querySelector('a[href="/settings/materials"]');
    expect(link?.textContent).toContain('Upload');
  });

  it('shows cover-letter writing-samples readiness with the count', async () => {
    const { fixture } = setup({
      resume: RESUME_META,
      samples: [
        { id: 1, kind: 'cover_letter', title: 'A', body: 'x' },
        { id: 2, kind: 'cover_letter', title: 'B', body: 'y' },
        { id: 3, kind: 'bio', title: 'C', body: 'z' },
      ],
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('2 cover-letter writing samples');
  });

  it('prompts to add writing samples when there are no cover-letter samples', async () => {
    const { fixture } = setup({ resume: RESUME_META, samples: [] });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No cover-letter writing samples');
    expect(el.querySelector('a[href="/settings/writing-samples"]')).toBeTruthy();
  });

  it('groups generated materials by application, showing kind, needs-review status, and date', async () => {
    const { fixture } = setup({ resume: RESUME_META, library: [RESUME_MATERIAL, LETTER_MATERIAL, QA_MATERIAL] });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('a[href="/applications/5"]')?.textContent).toContain('Acme Corp');
    expect(el.querySelector('a[href="/applications/7"]')?.textContent).toContain('Globex');
    expect(el.textContent).toContain('Tailored résumé');
    expect(el.textContent).toContain('Cover letter');
    expect(el.textContent).toContain('Q&A answer');
    expect(el.textContent).toContain('Needs review');
    expect(el.textContent).toContain('Why do you want to work here?');
  });

  it('downloads a résumé/cover-letter material via downloadMaterial', async () => {
    const { fixture, downloadMaterialSpy } = setup({ resume: RESUME_META, library: [RESUME_MATERIAL] });
    downloadMaterialSpy.mockReturnValue(of(new Blob(['docx'], { type: 'application/vnd.docx' })));
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButtonIn(rowContaining(el, 'Tailored résumé'), 'Download').dispatchEvent(new Event('click'));
    expect(downloadMaterialSpy).toHaveBeenCalledWith({ material_id: 1 });
  });

  it('lazily loads a Q&A answer on demand and copies its text', async () => {
    const { fixture, listApplicationMaterialsSpy } = setup({ resume: RESUME_META, library: [QA_MATERIAL] });
    listApplicationMaterialsSpy.mockReturnValue(
      of([{ id: 3, kind: 'qa', content: { text: 'Because the mission resonates.' } }] as PreparedMaterial[]),
    );
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    // Only one Q&A row, so its Show/Copy buttons are unique at the page level (Copy lives in a
    // sibling reveal panel, outside the row div itself).
    findButtonIn(el, 'Show answer').dispatchEvent(new Event('click'));
    await fixture.whenStable();
    fixture.detectChanges();

    expect(listApplicationMaterialsSpy).toHaveBeenCalledWith({ application_id: 7 });
    expect(el.textContent).toContain('Because the mission resonates.');

    findButtonIn(el, 'Copy').dispatchEvent(new Event('click'));
    expect(writeText).toHaveBeenCalledWith('Because the mission resonates.');
  });

  it('shows a strong empty state linking to the pipeline when nothing is generated', async () => {
    const { fixture } = setup({ resume: RESUME_META, library: [] });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Nothing generated yet');
    expect(el.querySelector('a[href="/pipeline"]')).toBeTruthy();
  });

  it('shows an error state when the library fails to load', async () => {
    const { fixture } = setup({ resume: RESUME_META, library: 'error' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Could not load your generated materials.');
  });
});
