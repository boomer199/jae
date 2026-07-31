/** Settings > Application materials section — upload/replace the base résumé and cover-letter
 * template DOCX files that ground the per-application materials panel's tailored generation. */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { MaterialsService } from '../../../api/services/materials.service';
import { ResumeDocumentMeta } from '../../../api/models/resume-document-meta';
import { CoverLetterTemplateMeta } from '../../../api/models/cover-letter-template-meta';
import { ButtonComponent } from '../../../ui/button/button.component';

const UPLOAD_ERROR_MESSAGE = "Couldn't upload that file — upload a .docx.";

@Component({
  selector: 'jae-settings-materials',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent],
  templateUrl: './materials.component.html',
})
export class MaterialsSectionComponent {
  private readonly api = inject(MaterialsService);

  readonly resumeMeta = signal<ResumeDocumentMeta | null>(null);
  readonly resumeLoading = signal(true);
  readonly uploadingResume = signal(false);
  readonly resumeError = signal<string | null>(null);

  readonly templateMeta = signal<CoverLetterTemplateMeta | null>(null);
  readonly templateLoading = signal(true);
  readonly uploadingTemplate = signal(false);
  readonly templateError = signal<string | null>(null);

  constructor() {
    this.api.getResume().subscribe({
      next: (meta) => {
        this.resumeMeta.set(meta);
        this.resumeLoading.set(false);
      },
      error: () => this.resumeLoading.set(false),
    });
    this.api.getCoverLetterTemplate().subscribe({
      next: (meta) => {
        this.templateMeta.set(meta);
        this.templateLoading.set(false);
      },
      error: () => this.templateLoading.set(false),
    });
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleDateString() : '—';
  }

  onResumeFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.uploadingResume.set(true);
    this.resumeError.set(null);
    this.api.uploadResume({ body: { file } }).subscribe({
      next: (meta) => {
        this.resumeMeta.set(meta);
        this.uploadingResume.set(false);
      },
      error: (err: HttpErrorResponse) => {
        this.uploadingResume.set(false);
        this.resumeError.set(this.errorMessage(err));
      },
    });
  }

  onTemplateFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.uploadingTemplate.set(true);
    this.templateError.set(null);
    this.api.uploadCoverLetterTemplate({ body: { file } }).subscribe({
      next: (meta) => {
        this.templateMeta.set(meta);
        this.uploadingTemplate.set(false);
      },
      error: (err: HttpErrorResponse) => {
        this.uploadingTemplate.set(false);
        this.templateError.set(this.errorMessage(err));
      },
    });
  }

  private errorMessage(err: HttpErrorResponse): string {
    return (err.error as { message?: string } | null)?.message ?? UPLOAD_ERROR_MESSAGE;
  }
}
