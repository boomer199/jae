/**
 * Materials hub (/materials) — ties the Phase 7 materials feature together: a base-materials
 * overview (base résumé + cover-letter writing-samples readiness) and a cross-application library
 * of every PreparedMaterial the user has generated, grouped by application with per-row download
 * (résumé/cover letter) or on-demand show/copy (Q&A answers).
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MaterialsService } from '../../api/services/materials.service';
import { ApplicationMaterialsService } from '../../api/services/application-materials.service';
import { SettingsConfigService } from '../../api/services/settings-config.service';
import { MaterialsLibraryItem } from '../../api/models/materials-library-item';
import { ResumeDocumentMeta } from '../../api/models/resume-document-meta';
import { ButtonComponent } from '../../ui/button/button.component';
import { CardComponent } from '../../ui/card/card.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';

const LIBRARY_ERROR_MESSAGE = 'Could not load your generated materials.';
const DOWNLOAD_ERROR_MESSAGE = 'Could not download that file.';
const QA_LOAD_ERROR_MESSAGE = 'Could not load the answer text.';
const COPY_RESET_MS = 2000;

interface MaterialGroup {
  applicationId: number;
  company: string;
  title: string;
  items: MaterialsLibraryItem[];
}

@Component({
  selector: 'jae-materials',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, ButtonComponent, CardComponent, TagComponent, SkeletonComponent, EmptyStateComponent],
  templateUrl: './materials.component.html',
})
export class MaterialsComponent {
  private readonly materialsApi = inject(MaterialsService);
  private readonly appMaterialsApi = inject(ApplicationMaterialsService);
  private readonly settingsApi = inject(SettingsConfigService);

  // --- Base materials overview -------------------------------------------------------------
  readonly resumeMeta = signal<ResumeDocumentMeta | null>(null);
  readonly resumeLoading = signal(true);
  readonly coverLetterSampleCount = signal<number | null>(null);
  readonly writingSamplesLoading = signal(true);

  // --- Generated materials library ---------------------------------------------------------
  readonly library = signal<MaterialsLibraryItem[]>([]);
  readonly libraryLoading = signal(true);
  readonly libraryError = signal<string | null>(null);
  readonly actionError = signal<string | null>(null);

  /** Application-detail groups, in the library's newest-first order (first appearance wins). */
  readonly groups = computed<MaterialGroup[]>(() => {
    const order: number[] = [];
    const byApp = new Map<number, MaterialGroup>();
    for (const item of this.library()) {
      const appId = item.application_id ?? 0;
      let group = byApp.get(appId);
      if (!group) {
        group = { applicationId: appId, company: item.company ?? '', title: item.title ?? '', items: [] };
        byApp.set(appId, group);
        order.push(appId);
      }
      group.items.push(item);
    }
    return order.map((id) => byApp.get(id) as MaterialGroup);
  });

  // Q&A answers carry no DOCX and their text is not in the library payload; it is lazy-loaded per
  // row from the owning application's materials list, keyed by material id.
  readonly qaText = signal<Record<number, string>>({});
  readonly qaLoadingId = signal<number | null>(null);
  readonly copiedId = signal<number | null>(null);

  private copyTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    this.loadResume();
    this.loadWritingSamples();
    this.loadLibrary();
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleDateString() : '—';
  }

  formatDateTime(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  kindLabel(item: MaterialsLibraryItem): string {
    if (item.kind === 'tailored_resume') return 'Tailored résumé';
    if (item.kind === 'cover_letter') return 'Cover letter';
    if (item.kind === 'qa') return 'Q&A answer';
    return item.kind ?? 'Material';
  }

  needsReview(item: MaterialsLibraryItem): boolean {
    return item.status === 'needs_review';
  }

  hasFile(item: MaterialsLibraryItem): boolean {
    return item.kind === 'tailored_resume' || item.kind === 'cover_letter';
  }

  isQaOpen(item: MaterialsLibraryItem): boolean {
    return item.id != null && item.id in this.qaText();
  }

  qaAnswer(item: MaterialsLibraryItem): string {
    return item.id != null ? (this.qaText()[item.id] ?? '') : '';
  }

  /** Standard blob→object-URL→click→revoke download of a generated DOCX. */
  download(item: MaterialsLibraryItem): void {
    if (item.id == null) return;
    this.actionError.set(null);
    this.materialsApi.downloadMaterial({ material_id: item.id }).subscribe({
      next: (blob) => this.saveBlob(blob, `${item.kind ?? 'material'}-${item.id}.docx`),
      error: () => this.actionError.set(DOWNLOAD_ERROR_MESSAGE),
    });
  }

  downloadResume(): void {
    const meta = this.resumeMeta();
    this.actionError.set(null);
    this.materialsApi.downloadResume().subscribe({
      next: (blob) => this.saveBlob(blob, meta?.filename ?? 'resume.docx'),
      error: () => this.actionError.set(DOWNLOAD_ERROR_MESSAGE),
    });
  }

  /** Reveal a Q&A answer's text (lazy-loaded once), or toggle it back closed. */
  toggleQa(item: MaterialsLibraryItem): void {
    if (item.id == null) return;
    if (item.id in this.qaText()) {
      const next = { ...this.qaText() };
      delete next[item.id];
      this.qaText.set(next);
      return;
    }
    this.actionError.set(null);
    this.qaLoadingId.set(item.id);
    this.appMaterialsApi.listApplicationMaterials({ application_id: item.application_id ?? 0 }).subscribe({
      next: (list) => {
        this.qaLoadingId.set(null);
        const match = list.find((m) => m.id === item.id);
        const content = match?.content as { text?: string } | null | undefined;
        this.qaText.set({ ...this.qaText(), [item.id as number]: content?.text ?? '' });
      },
      error: () => {
        this.qaLoadingId.set(null);
        this.actionError.set(QA_LOAD_ERROR_MESSAGE);
      },
    });
  }

  copyQa(item: MaterialsLibraryItem): void {
    if (item.id == null) return;
    const text = this.qaText()[item.id] ?? '';
    const id = item.id;
    navigator.clipboard?.writeText(text).then(
      () => {
        this.copiedId.set(id);
        clearTimeout(this.copyTimer);
        this.copyTimer = setTimeout(() => this.copiedId.set(null), COPY_RESET_MS);
      },
      () => {
        // Clipboard access can be denied by the browser; the answer text stays visible and
        // selectable in the row, so this is a silent no-op rather than a hard error.
      },
    );
  }

  private saveBlob(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  }

  private loadResume(): void {
    // A missing base résumé is a 404 from getResume, not a page error — treat any failure as "none".
    this.materialsApi.getResume().subscribe({
      next: (meta) => {
        this.resumeMeta.set(meta);
        this.resumeLoading.set(false);
      },
      error: () => this.resumeLoading.set(false),
    });
  }

  private loadWritingSamples(): void {
    this.settingsApi.listWritingSamples().subscribe({
      next: (samples) => {
        this.coverLetterSampleCount.set(samples.filter((s) => s.kind === 'cover_letter').length);
        this.writingSamplesLoading.set(false);
      },
      error: () => {
        this.coverLetterSampleCount.set(null);
        this.writingSamplesLoading.set(false);
      },
    });
  }

  private loadLibrary(): void {
    this.libraryLoading.set(true);
    this.libraryError.set(null);
    this.materialsApi.listMaterials().subscribe({
      next: (list) => {
        this.library.set(list);
        this.libraryLoading.set(false);
      },
      error: () => {
        this.libraryLoading.set(false);
        this.libraryError.set(LIBRARY_ERROR_MESSAGE);
      },
    });
  }
}
