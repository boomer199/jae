/** Settings > Application materials section — upload/replace the base résumé DOCX that grounds
 * the per-application materials panel's tailored generation. */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { MaterialsService } from '../../../api/services/materials.service';
import { ResumeDocumentMeta } from '../../../api/models/resume-document-meta';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';

const UPLOAD_ERROR_MESSAGE = "Couldn't upload that file — upload a .docx.";

@Component({
  selector: 'jae-settings-materials',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, CardComponent],
  templateUrl: './materials.component.html',
})
export class MaterialsSectionComponent {
  private readonly api = inject(MaterialsService);

  readonly resumeMeta = signal<ResumeDocumentMeta | null>(null);
  readonly resumeLoading = signal(true);
  readonly uploadingResume = signal(false);
  readonly resumeError = signal<string | null>(null);

  constructor() {
    this.api.getResume().subscribe({
      next: (meta) => {
        this.resumeMeta.set(meta);
        this.resumeLoading.set(false);
      },
      error: () => this.resumeLoading.set(false),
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

  private errorMessage(err: HttpErrorResponse): string {
    return (err.error as { message?: string } | null)?.message ?? UPLOAD_ERROR_MESSAGE;
  }
}
