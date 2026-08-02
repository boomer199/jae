/** Unit tests for MaterialsSectionComponent — the base-résumé upload control: renders the upload
 * control, shows the stored filename after a successful upload, and shows a validation message
 * when the upload is rejected. */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MaterialsSectionComponent } from './materials.component';
import { MaterialsService } from '../../../api/services/materials.service';
import { ResumeDocumentMeta } from '../../../api/models/resume-document-meta';

const NOT_FOUND = () => throwError(() => new HttpErrorResponse({ status: 404 }));

function setup(initialResume?: ResumeDocumentMeta) {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const api = TestBed.inject(MaterialsService);
  const getResumeSpy = vi.spyOn(api, 'getResume').mockReturnValue(initialResume ? of(initialResume) : NOT_FOUND());
  const uploadResumeSpy = vi.spyOn(api, 'uploadResume');
  const fixture = TestBed.createComponent(MaterialsSectionComponent);
  fixture.detectChanges();
  return { fixture, getResumeSpy, uploadResumeSpy };
}

function fileInput(el: HTMLElement, label: string): HTMLInputElement {
  const input = el.querySelector(`input[type="file"][aria-label="${label}"]`) as HTMLInputElement | null;
  if (!input) throw new Error(`no file input found for ${label}`);
  return input;
}

function selectFile(input: HTMLInputElement, file: File): void {
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  input.dispatchEvent(new Event('change'));
}

describe('MaterialsSectionComponent', () => {
  it('renders an upload control for the résumé', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(fileInput(el, 'Upload résumé file')).toBeTruthy();
    expect(el.textContent).toContain('No résumé uploaded yet.');
  });

  it('renders the stored résumé filename fetched on init', async () => {
    const { fixture } = setup({ filename: 'old-resume.docx', uploaded_at: '2026-06-01T00:00:00Z' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('old-resume.docx');
  });

  it('selecting a résumé file uploads it and shows the stored filename after', async () => {
    const { fixture, uploadResumeSpy } = setup();
    uploadResumeSpy.mockReturnValue(of({ filename: 'resume.docx', uploaded_at: '2026-07-20T00:00:00Z' }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const input = fileInput(el, 'Upload résumé file');
    const file = new File(['docx bytes'], 'resume.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    selectFile(input, file);
    fixture.detectChanges();

    expect(uploadResumeSpy).toHaveBeenCalledWith({ body: { file } });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('resume.docx');
  });

  it('shows a validation message when the résumé upload is rejected', async () => {
    const { fixture, uploadResumeSpy } = setup();
    uploadResumeSpy.mockReturnValue(
      throwError(
        () =>
          new HttpErrorResponse({
            status: 422,
            error: { message: 'Upload a .docx so we can keep your formatting identical' },
          }),
      ),
    );
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const input = fileInput(el, 'Upload résumé file');
    const file = new File(['not a docx'], 'resume.txt', { type: 'text/plain' });
    selectFile(input, file);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Upload a .docx so we can keep your formatting identical');
  });
});
