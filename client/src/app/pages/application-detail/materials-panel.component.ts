/** Reusable materials panel (application detail + job detail) — three cost-gated AI actions
 * (résumé/cover letter/Q&A) via the followups estimate→confirm→run→poll pattern, a newest-first
 * history with DOCX download/Copy, a per-bullet before/after diff for tailored résumés, and an
 * optional deferred `applicationId` resolver for auto-track. */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, effect, inject, input, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { Subscription, switchMap, timer } from 'rxjs';
import { MaterialsService } from '../../api/services/materials.service';
import { ApplicationMaterialsService } from '../../api/services/application-materials.service';
import { PreparedMaterial } from '../../api/models/prepared-material';
import { MaterialsEstimate } from '../../api/models/materials-estimate';
import { MaterialsRunProgress } from '../../api/models/materials-run-progress';
import { MaterialsRunRequest } from '../../api/models/materials-run-request';
import { ButtonComponent } from '../../ui/button/button.component';
import { CardComponent } from '../../ui/card/card.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { CostConfirmDialogComponent } from '../../ui/cost-confirm-dialog/cost-confirm-dialog.component';

type MaterialKind = MaterialsRunRequest['kind'];

const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
// Must match the literal message the backend's `abort(422, ...)` sends for kind="tailored_resume"
// with no uploaded ResumeDocument (jae/api/materials.py) -- used to swap in a Settings CTA link.
const NO_RESUME_MESSAGE = 'Upload a base résumé first.';
const ESTIMATE_ERROR_MESSAGE = 'Could not load the generation cost estimate.';
const RUN_ERROR_MESSAGE = 'Could not start generating.';
const GENERATION_FAILED_MESSAGE = 'Generation failed — please try again.';
const POLL_ERROR_MESSAGE = 'Lost connection while checking generation progress.';
const LOAD_ERROR_MESSAGE = 'Could not load materials.';
const DOWNLOAD_ERROR_MESSAGE = 'Could not download that file.';
const NO_APPLICATION_MESSAGE = 'Could not resolve an application to generate materials for.';
const RUN_POLL_MS = 1500;
const COPY_RESET_MS = 2000;

@Component({
  selector: 'jae-materials-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, CardComponent, SkeletonComponent, CostConfirmDialogComponent, RouterLink],
  templateUrl: './materials-panel.component.html',
})
export class MaterialsPanelComponent implements OnDestroy {
  private readonly materialsApi = inject(MaterialsService);
  private readonly appMaterialsApi = inject(ApplicationMaterialsService);

  /** Known applicationId (application detail always has one). */
  readonly applicationId = input<number | null>(null);
  /** Deferred resolver used when applicationId is unknown at mount (job detail: track-on-generate). */
  readonly resolveApplicationId = input<(() => Promise<number>) | null>(null);

  readonly materials = signal<PreparedMaterial[]>([]);
  readonly loadingMaterials = signal(false);
  readonly loadError = signal<string | null>(null);

  readonly question = signal('');
  readonly showQuestionBox = signal(false);

  readonly loadingEstimate = signal(false);
  readonly showCostConfirm = signal(false);
  readonly estimate = signal<MaterialsEstimate | null>(null);

  readonly starting = signal(false);
  readonly progress = signal<MaterialsRunProgress | null>(null);
  readonly runError = signal<string | null>(null);
  readonly noBaseResumeError = computed(() => this.runError() === NO_RESUME_MESSAGE);
  readonly running = computed(() => this.progress()?.status === 'running');
  readonly actionsDisabled = computed(() => this.loadingEstimate() || this.starting() || this.running());

  readonly copiedId = signal<number | null>(null);

  readonly sortedMaterials = computed(() =>
    [...this.materials()].sort((a, b) => {
      const at = a.generated_at ? Date.parse(a.generated_at) : 0;
      const bt = b.generated_at ? Date.parse(b.generated_at) : 0;
      if (bt !== at) return bt - at;
      return (b.id ?? 0) - (a.id ?? 0);
    }),
  );

  private pendingKind: MaterialKind | null = null;
  private pendingQuestion: string | null = null;
  private pollSub: Subscription | null = null;
  private copyTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    effect(() => {
      const id = this.applicationId();
      if (id != null) {
        this.loadMaterials(id);
      } else {
        this.materials.set([]);
      }
    });
  }

  ngOnDestroy(): void {
    this.pollSub?.unsubscribe();
    clearTimeout(this.copyTimer);
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  kindLabel(material: PreparedMaterial): string {
    if (material.kind === 'qa') return material.question ? `Answer — ${material.question}` : 'Answer';
    if (material.kind === 'cover_letter') return 'Cover letter';
    if (material.kind === 'tailored_resume') return 'Tailored résumé';
    return material.kind ?? 'Material';
  }

  answerText(material: PreparedMaterial): string {
    const content = material.content as { text?: string } | null | undefined;
    return content?.text ?? '';
  }

  /** Grounding note for cover_letter/qa results — content.kept/content.dropped come from
   * letter.py's fabrication-filter pass (background.py): kept = sentences backed by the user's
   * résumé/writing (or conventional), dropped = unsupported claims cut. Null for résumé rows or
   * when the counts are missing. */
  sentenceMatchNote(material: PreparedMaterial): string | null {
    if (material.kind !== 'cover_letter' && material.kind !== 'qa') return null;
    const content = material.content as { kept?: number; dropped?: number } | null | undefined;
    const kept = content?.kept;
    const dropped = content?.dropped;
    if (typeof kept !== 'number' || typeof dropped !== 'number') return null;
    const total = kept + dropped;
    if (total === 0) return null;
    if (dropped === 0) return `All ${total} sentences are grounded in your résumé and writing.`;
    return `${kept} of ${total} sentences kept — ${dropped} cut as unsupported by your résumé or writing.`;
  }

  toggleQuestionBox(): void {
    this.showQuestionBox.update((v) => !v);
  }

  onQuestionInput(value: string): void {
    this.question.set(value);
  }

  requestEstimate(kind: MaterialKind, question?: string): void {
    if (this.actionsDisabled()) return;
    this.runError.set(null);
    this.pendingKind = kind;
    this.pendingQuestion = question ?? null;
    this.loadingEstimate.set(true);
    this.materialsApi.getMaterialsEstimate({ kind }).subscribe({
      next: (est) => {
        this.loadingEstimate.set(false);
        this.estimate.set(est);
        this.showCostConfirm.set(true);
      },
      error: () => {
        this.loadingEstimate.set(false);
        this.runError.set(ESTIMATE_ERROR_MESSAGE);
      },
    });
  }

  cancelRun(): void {
    this.showCostConfirm.set(false);
  }

  confirmRun(): void {
    this.showCostConfirm.set(false);
    const kind = this.pendingKind;
    if (!kind) return;
    this.runError.set(null);
    this.starting.set(true);
    void this.startRun(kind, this.pendingQuestion);
  }

  /** Before/after bullet edits for a tailored résumé (content.bullet_map from resume.py), shown
   * as an inline diff so the user reviews exactly what the AI changed. Since every edit is
   * equal-or-shorter than the original, this diff is also the proof the layout stays intact.
   * Empty for other kinds, or when the model changed nothing. */
  bulletChanges(material: PreparedMaterial): { index: number; before: string; after: string }[] {
    if (material.kind !== 'tailored_resume') return [];
    const content = material.content as
      | { bullet_map?: { index: number; before: string; after: string }[] }
      | null
      | undefined;
    return content?.bullet_map ?? [];
  }

  /** The generated DOCX is the deliverable (the user exports a PDF from Word/Docs if a portal
   * needs one). Standard blob→object-URL→click→revoke download. */
  downloadDocx(material: PreparedMaterial): void {
    if (material.id == null) return;
    this.materialsApi.downloadMaterial({ material_id: material.id }).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = `${material.kind ?? 'material'}-${material.id}.docx`;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        URL.revokeObjectURL(url);
      },
      error: () => this.runError.set(DOWNLOAD_ERROR_MESSAGE),
    });
  }

  copyAnswer(material: PreparedMaterial): void {
    const text = this.answerText(material);
    const id = material.id ?? null;
    navigator.clipboard?.writeText(text).then(
      () => {
        this.copiedId.set(id);
        clearTimeout(this.copyTimer);
        this.copyTimer = setTimeout(() => this.copiedId.set(null), COPY_RESET_MS);
      },
      () => {
        // Clipboard access can be denied by the browser; the answer text is still visible and
        // selectable in the row, so this is a silent no-op rather than a hard error.
      },
    );
  }

  private async startRun(kind: MaterialKind, question: string | null): Promise<void> {
    const applicationId = await this.ensureApplicationId();
    if (applicationId == null) {
      this.starting.set(false);
      this.runError.set(NO_APPLICATION_MESSAGE);
      return;
    }
    const body: MaterialsRunRequest = kind === 'qa' ? { kind, question: question ?? undefined } : { kind };
    this.appMaterialsApi.runMaterials({ application_id: applicationId, body }).subscribe({
      next: (res) => {
        this.starting.set(false);
        this.progress.set({ status: 'running', stage: 'starting' });
        this.pollRun(res.token ?? '', applicationId);
      },
      error: (err: HttpErrorResponse) => {
        this.starting.set(false);
        const message = (err.error as { message?: string } | null)?.message;
        this.runError.set(message ?? (err.status === 422 ? NO_KEY_MESSAGE : RUN_ERROR_MESSAGE));
      },
    });
  }

  private async ensureApplicationId(): Promise<number | null> {
    const existing = this.applicationId();
    if (existing != null) return existing;
    const resolver = this.resolveApplicationId();
    if (!resolver) return null;
    try {
      return await resolver();
    } catch {
      return null;
    }
  }

  private pollRun(token: string, applicationId: number): void {
    this.pollSub?.unsubscribe();
    this.pollSub = timer(0, RUN_POLL_MS)
      .pipe(switchMap(() => this.materialsApi.getMaterialsRunProgress({ token })))
      .subscribe({
        next: (progress) => {
          this.progress.set(progress);
          if (progress.status === 'done' || progress.status === 'error') {
            this.pollSub?.unsubscribe();
            this.pollSub = null;
            if (progress.status === 'done') {
              this.question.set('');
              this.showQuestionBox.set(false);
            } else {
              this.runError.set(GENERATION_FAILED_MESSAGE);
            }
            this.loadMaterials(applicationId);
          }
        },
        error: () => {
          this.pollSub?.unsubscribe();
          this.pollSub = null;
          this.progress.set(null);
          this.runError.set(POLL_ERROR_MESSAGE);
        },
      });
  }

  private loadMaterials(applicationId: number): void {
    this.loadingMaterials.set(true);
    this.loadError.set(null);
    this.appMaterialsApi.listApplicationMaterials({ application_id: applicationId }).subscribe({
      next: (list) => {
        this.materials.set(list);
        this.loadingMaterials.set(false);
      },
      error: () => {
        this.loadingMaterials.set(false);
        this.loadError.set(LOAD_ERROR_MESSAGE);
      },
    });
  }
}
