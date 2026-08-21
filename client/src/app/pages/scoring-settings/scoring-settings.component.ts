/**
 * Scoring Settings — plain-language deterministic tuning (presets, per-dimension importance +
 * must-have gates) with a free live preview and "Re-score now", above a relocated paid AI-scoring
 * section (threshold auto-save, cost estimate, and the confirm-gated run).
 */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Subscription, firstValueFrom, switchMap, timer } from 'rxjs';
import { ScoringService } from '../../api/services/scoring.service';
import { AiEstimate } from '../../api/models/ai-estimate';
import { AiRunProgress } from '../../api/models/ai-run-progress';
import { PreviewDimension } from '../../api/models/preview-dimension';
import { PreviewItem } from '../../api/models/preview-item';
import { ScoringDimension } from '../../api/models/scoring-dimension';
import { ScoringPreset } from '../../api/models/scoring-preset';
import { ButtonComponent } from '../../ui/button/button.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { SelectComponent, SelectOption } from '../../ui/select/select.component';
import { CostConfirmDialogComponent } from '../../ui/cost-confirm-dialog/cost-confirm-dialog.component';
import { DimensionCardComponent, DimensionState } from './dimension-card.component';

const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
const AI_POLL_MS = 1500;
const LOAD_ERROR_MESSAGE = 'Could not load scoring settings.';
const ESTIMATE_ERROR_MESSAGE = 'Could not load the AI cost estimate.';
const SAVE_ERROR_MESSAGE = 'Could not save. Try again.';
const POLL_ERROR_MESSAGE = 'Lost connection while checking AI scoring progress.';
const PRESET_ERROR_MESSAGE = 'Could not apply that preset. Try again.';
const PREVIEW_ERROR_MESSAGE = 'Could not load the preview.';
const RESCORE_ERROR_MESSAGE = 'Could not re-score. Try again.';

const DIMENSION_LABELS: Record<string, string> = {
  role_match: 'Role title match',
  seniority_fit: 'Seniority',
  skills_match: 'Skills',
  location: 'Location',
  comp: 'Compensation',
  company_fit: 'Company fit',
  recency: 'Freshness',
  source_quality: 'Description quality',
  application_friction: 'Quick to apply',
};

const THRESHOLD_DEBOUNCE_MS = 400;
// The live preview is free and instant, but debounce it so dragging a slider fires one request.
const PREVIEW_DEBOUNCE_MS = 350;
const DEFAULT_MIN_RAW = 50;

// BYO-key AI scoring costs money, so the run defaults to only recently discovered jobs rather
// than the whole backlog; "0" is the wire sentinel for "all time" (see AiRunRequestSchema).
const DEFAULT_SINCE_DAYS = 7;
const SINCE_DAYS_OPTIONS: readonly { value: string; label: string }[] = [
  { value: '1', label: '1 day' },
  { value: '7', label: '7 days' },
  { value: '30', label: '30 days' },
  { value: '90', label: '90 days' },
  { value: '0', label: 'All time' },
];

function humanize(key: string): string {
  const spaced = key.replace(/_/g, ' ');
  return spaced.length > 0 ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : spaced;
}

function toDimensionState(dim: ScoringDimension): DimensionState {
  const key = dim.key ?? '';
  return {
    key,
    label: DIMENSION_LABELS[key] ?? humanize(key),
    weight: dim.weight ?? 0,
    intent_text: dim.intent_text ?? '',
    config: (dim.config ?? {}) as Record<string, unknown>,
  };
}

@Component({
  selector: 'jae-scoring-settings',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, SkeletonComponent, SelectComponent, DimensionCardComponent, CostConfirmDialogComponent],
  templateUrl: './scoring-settings.component.html',
})
export class ScoringSettingsComponent implements OnDestroy {
  protected readonly scoringApi = inject(ScoringService);

  readonly loading = signal(true);
  readonly loadError = signal<string | null>(null);
  readonly saving = signal(false);
  readonly saved = signal(false);
  readonly saveError = signal<string | null>(null);

  readonly dims = signal<DimensionState[]>([]);
  readonly aiThreshold = signal(70);
  readonly perRunCap = signal(200);

  // Presets — a starting point that fills the fields below; the user fine-tunes after.
  readonly presets = signal<ScoringPreset[]>([]);
  readonly selectedPreset = signal('');
  readonly applyingPreset = signal(false);
  readonly presetError = signal<string | null>(null);
  readonly presetOptions = computed<SelectOption[]>(() => [
    { value: '', label: 'Choose a preset…' },
    ...this.presets().map((p) => ({ value: p.key ?? '', label: p.label ?? p.key ?? '' })),
  ]);
  readonly presetDescription = computed(
    () => this.presets().find((p) => p.key === this.selectedPreset())?.description ?? '',
  );

  // Live preview — re-ranks already-scored jobs under the proposed weights + must-have gates.
  readonly previewItems = signal<PreviewItem[]>([]);
  readonly previewScoredCount = signal(0);
  readonly previewing = signal(false);
  readonly previewError = signal<string | null>(null);
  readonly hasPreviewed = signal(false);

  // Re-score now — a full deterministic re-run, needed for keyword/threshold edits the preview
  // can't reflect.
  readonly rescoring = signal(false);
  readonly rescoreResult = signal<number | null>(null);
  readonly rescoreError = signal<string | null>(null);

  readonly sinceDaysOptions = SINCE_DAYS_OPTIONS;
  readonly sinceDaysText = signal(String(DEFAULT_SINCE_DAYS));
  // 0 on the wire means "all time" (no recency cap) -- see AiRunRequestSchema.since_days.
  readonly sinceDays = computed(() => Number(this.sinceDaysText()));

  readonly estimating = signal(false);
  readonly estimateError = signal<string | null>(null);
  readonly aiEstimate = signal<AiEstimate | null>(null);
  readonly estimateLabel = computed(() => {
    const est = this.aiEstimate();
    if (!est) return null;
    return `≈${est.capped ?? 0} · est $${(est.est_cost_usd ?? 0).toFixed(2)}`;
  });
  // Honest cap surfacing (spec §5 "never silent truncation"): when the eligible set is larger
  // than what a run will actually score, say so explicitly instead of only showing the capped
  // count.
  readonly cappedNotice = computed(() => {
    const est = this.aiEstimate();
    if (!est || est.eligible == null || est.capped == null) return null;
    return est.eligible > est.capped ? `scored top ${est.capped} of ${est.eligible}` : null;
  });

  readonly showCostConfirm = signal(false);
  readonly loadingRunEstimate = signal(false);
  readonly startingAiRun = signal(false);
  readonly aiRunProgress = signal<AiRunProgress | null>(null);
  readonly aiRunError = signal<string | null>(null);
  // Same honest-cap surfacing as cappedNotice above, but for the live run's progress payload
  // rather than the pre-run estimate.
  readonly progressCappedNotice = computed(() => {
    const progress = this.aiRunProgress();
    if (!progress || progress.eligible == null || progress.capped == null) return null;
    return progress.eligible > progress.capped
      ? `scored top ${progress.capped} of ${progress.eligible}`
      : null;
  });
  readonly aiRunning = computed(() => this.aiRunProgress()?.status === 'running');

  private thresholdTimer: ReturnType<typeof setTimeout> | undefined;
  private previewTimer: ReturnType<typeof setTimeout> | undefined;
  private pollSub: Subscription | null = null;

  constructor() {
    this.scoringApi.getScoringProfile().subscribe({
      next: (profile) => {
        this.applyProfile(profile);
        this.loading.set(false);
        this.refreshEstimate();
        this.schedulePreview();
      },
      error: () => {
        this.loading.set(false);
        this.loadError.set(LOAD_ERROR_MESSAGE);
      },
    });
    this.scoringApi.listScoringPresets().subscribe({
      next: (presets) => this.presets.set(presets ?? []),
      error: () => this.presets.set([]),
    });
  }

  ngOnDestroy(): void {
    clearTimeout(this.thresholdTimer);
    clearTimeout(this.previewTimer);
    this.pollSub?.unsubscribe();
  }

  private applyProfile(profile: {
    dimensions?: ScoringDimension[];
    ai_threshold?: number;
    per_run_cap?: number;
  }): void {
    this.dims.set((profile.dimensions ?? []).map(toDimensionState));
    this.aiThreshold.set(profile.ai_threshold ?? 70);
    this.perRunCap.set(profile.per_run_cap ?? 200);
  }

  onDimensionChanged(updated: DimensionState): void {
    this.dims.update((list) => list.map((d) => (d.key === updated.key ? updated : d)));
    this.saved.set(false);
    this.schedulePreview();
  }

  onPresetChange(key: string): void {
    if (!key) return;
    this.selectedPreset.set(key);
    this.applyingPreset.set(true);
    this.presetError.set(null);
    this.saved.set(false);
    this.scoringApi.applyScoringPreset({ body: { preset: key } }).subscribe({
      next: (profile) => {
        this.applyProfile(profile);
        this.applyingPreset.set(false);
        this.refreshEstimate();
        this.schedulePreview();
      },
      error: () => {
        this.applyingPreset.set(false);
        this.presetError.set(PRESET_ERROR_MESSAGE);
      },
    });
  }

  onThresholdInput(raw: string): void {
    const value = Number(raw);
    this.aiThreshold.set(value);
    this.saved.set(false);
    clearTimeout(this.thresholdTimer);
    this.thresholdTimer = setTimeout(() => this.persistThresholdAndEstimate(value), THRESHOLD_DEBOUNCE_MS);
  }

  onCapInput(raw: string): void {
    this.perRunCap.set(Math.max(1, Number(raw) || 1));
    this.saved.set(false);
  }

  async save(): Promise<void> {
    this.saving.set(true);
    this.saved.set(false);
    this.saveError.set(null);
    try {
      const profile = await firstValueFrom(
        this.scoringApi.updateScoringProfile({
          body: {
            ai_threshold: this.aiThreshold(),
            per_run_cap: this.perRunCap(),
            dimensions: this.dims().map((d) => ({
              key: d.key,
              weight: d.weight,
              intent_text: d.intent_text,
              config: d.config,
            })),
          },
        }),
      );
      this.applyProfile(profile);
      this.saved.set(true);
      this.refreshEstimate();
    } catch {
      this.saveError.set(SAVE_ERROR_MESSAGE);
    } finally {
      this.saving.set(false);
    }
  }

  // Re-rank the user's already-scored jobs under the proposed weights + must-have gates. Free and
  // instant, so run it on every weight/gate change (debounced).
  private schedulePreview(): void {
    clearTimeout(this.previewTimer);
    this.previewTimer = setTimeout(() => this.runPreview(), PREVIEW_DEBOUNCE_MS);
  }

  private buildPreviewDimensions(): PreviewDimension[] {
    return this.dims().map((d) => ({
      key: d.key,
      weight: d.weight,
      required: d.config['required'] === true,
      min_raw: typeof d.config['min_raw'] === 'number' ? (d.config['min_raw'] as number) : DEFAULT_MIN_RAW,
    }));
  }

  private runPreview(): void {
    this.previewing.set(true);
    this.previewError.set(null);
    this.scoringApi.previewScoring({ body: { dimensions: this.buildPreviewDimensions() } }).subscribe({
      next: (result) => {
        this.previewItems.set(result.items ?? []);
        this.previewScoredCount.set(result.scored_count ?? 0);
        this.previewing.set(false);
        this.hasPreviewed.set(true);
      },
      error: () => {
        this.previewing.set(false);
        this.previewError.set(PREVIEW_ERROR_MESSAGE);
      },
    });
  }

  rescoreNow(): void {
    this.rescoring.set(true);
    this.rescoreError.set(null);
    this.rescoreResult.set(null);
    this.scoringApi.runDeterministicScoring().subscribe({
      next: (res) => {
        this.rescoring.set(false);
        this.rescoreResult.set(res.scored ?? 0);
        this.refreshEstimate();
        this.schedulePreview();
      },
      error: () => {
        this.rescoring.set(false);
        this.rescoreError.set(RESCORE_ERROR_MESSAGE);
      },
    });
  }

  protected round(value: number | undefined): number {
    return Math.round(value ?? 0);
  }

  onSinceDaysChange(raw: string): void {
    this.sinceDaysText.set(raw);
    this.refreshEstimate();
  }

  protected refreshEstimate(): void {
    this.estimating.set(true);
    this.estimateError.set(null);
    this.scoringApi.getAiEstimate({ since_days: this.sinceDays() }).subscribe({
      next: (est) => {
        this.aiEstimate.set(est);
        this.estimating.set(false);
      },
      error: () => {
        this.estimating.set(false);
        this.estimateError.set(ESTIMATE_ERROR_MESSAGE);
      },
    });
  }

  private persistThresholdAndEstimate(value: number): void {
    this.estimating.set(true);
    this.estimateError.set(null);
    this.scoringApi.updateScoringProfile({ body: { ai_threshold: value } }).subscribe({
      next: () => this.refreshEstimate(),
      error: () => {
        this.estimating.set(false);
        this.estimateError.set(ESTIMATE_ERROR_MESSAGE);
      },
    });
  }

  requestAiRun(): void {
    if (this.aiRunning() || this.startingAiRun()) return;
    this.aiRunError.set(null);
    this.loadingRunEstimate.set(true);
    this.scoringApi.getAiEstimate({ since_days: this.sinceDays() }).subscribe({
      next: (est) => {
        this.loadingRunEstimate.set(false);
        this.aiEstimate.set(est);
        this.showCostConfirm.set(true);
      },
      error: () => {
        this.loadingRunEstimate.set(false);
        this.aiRunError.set(ESTIMATE_ERROR_MESSAGE);
      },
    });
  }

  cancelAiRun(): void {
    this.showCostConfirm.set(false);
  }

  confirmAiRun(): void {
    this.showCostConfirm.set(false);
    this.aiRunError.set(null);
    this.startingAiRun.set(true);
    // Pass the count the user actually confirmed in the dialog through to the run request, so
    // the backend can clamp to it -- closing the estimate->run TOCTOU window where more jobs
    // could have become eligible between the estimate and the confirm click. since_days rides
    // along too, so the run scores exactly the recency window the estimate priced out.
    const expectedCount = this.aiEstimate()?.capped ?? 0;
    this.scoringApi
      .runAiScoring({ body: { expected_count: expectedCount, since_days: this.sinceDays() } })
      .subscribe({
        next: (res) => {
          this.startingAiRun.set(false);
          this.aiRunProgress.set({ status: 'running', done: 0, total: 0, stage: 'starting' });
          this.pollAiRun(res.token ?? '');
        },
        error: (err: HttpErrorResponse) => {
          this.startingAiRun.set(false);
          this.aiRunError.set(err.status === 422 ? NO_KEY_MESSAGE : 'Could not start AI scoring.');
        },
      });
  }

  private pollAiRun(token: string): void {
    this.pollSub?.unsubscribe();
    this.pollSub = timer(0, AI_POLL_MS)
      .pipe(switchMap(() => this.scoringApi.getAiRunProgress({ token })))
      .subscribe({
        next: (progress) => {
          this.aiRunProgress.set(progress);
          if (progress.status === 'done' || progress.status === 'error') {
            this.pollSub?.unsubscribe();
            this.pollSub = null;
            this.refreshEstimate();
          }
        },
        error: () => {
          // A failed poll (network blip, etc.) must not leave the Run button permanently
          // disabled -- aiRunning() derives from aiRunProgress()?.status, so clearing it here
          // is what un-sticks the UI.
          this.pollSub?.unsubscribe();
          this.pollSub = null;
          this.aiRunProgress.set(null);
          this.aiRunError.set(POLL_ERROR_MESSAGE);
        },
      });
  }
}
