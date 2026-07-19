/**
 * Scoring Settings — per-dimension weight sliders + intent + structured config, an AI-threshold
 * control with a debounced cost estimate, a free client-side live re-rank preview, and Save.
 */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Subscription, firstValueFrom, forkJoin, switchMap, timer } from 'rxjs';
import { ScoringService } from '../../api/services/scoring.service';
import { JobsService } from '../../api/services/jobs.service';
import { AiEstimate } from '../../api/models/ai-estimate';
import { AiRunProgress } from '../../api/models/ai-run-progress';
import { ScoringDimension } from '../../api/models/scoring-dimension';
import { ButtonComponent } from '../../ui/button/button.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { CostConfirmDialogComponent } from '../../ui/cost-confirm-dialog/cost-confirm-dialog.component';
import { DimensionCardComponent, DimensionState } from './dimension-card.component';
import { Breakdown, recomputeFromBreakdown } from './scoring-math';

const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
const AI_POLL_MS = 1500;

const DIMENSION_LABELS: Record<string, string> = {
  role_match: 'Role match',
  seniority_fit: 'Seniority fit',
  skills_match: 'Skills match',
  location: 'Location',
  comp: 'Compensation',
  company_fit: 'Company fit',
  recency: 'Recency',
  source_quality: 'Source quality',
  application_friction: 'Application friction',
};

const PREVIEW_LIMIT = 8;
const THRESHOLD_DEBOUNCE_MS = 400;

interface PreviewJob {
  id: number;
  company: string;
  title: string;
  breakdown: Breakdown;
}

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
  imports: [ButtonComponent, SkeletonComponent, DimensionCardComponent, CostConfirmDialogComponent],
  templateUrl: './scoring-settings.component.html',
})
export class ScoringSettingsComponent implements OnDestroy {
  protected readonly scoringApi = inject(ScoringService);
  private readonly jobsApi = inject(JobsService);

  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly saved = signal(false);

  readonly dims = signal<DimensionState[]>([]);
  readonly aiThreshold = signal(70);
  readonly perRunCap = signal(200);

  readonly estimating = signal(false);
  readonly aiEstimate = signal<AiEstimate | null>(null);
  readonly estimateLabel = computed(() => {
    const est = this.aiEstimate();
    if (!est) return null;
    return `≈${est.capped ?? 0} · est $${(est.est_cost_usd ?? 0).toFixed(2)}`;
  });

  private readonly previewJobs = signal<PreviewJob[]>([]);
  readonly rankedPreview = computed(() => {
    const weights = Object.fromEntries(this.dims().map((d) => [d.key, d.weight]));
    return this.previewJobs()
      .map((job) => ({ ...job, score: recomputeFromBreakdown(job.breakdown, weights) }))
      .sort((a, b) => b.score - a.score);
  });

  readonly showCostConfirm = signal(false);
  readonly loadingRunEstimate = signal(false);
  readonly startingAiRun = signal(false);
  readonly aiRunProgress = signal<AiRunProgress | null>(null);
  readonly aiRunError = signal<string | null>(null);
  readonly aiRunning = computed(() => this.aiRunProgress()?.status === 'running');

  private thresholdTimer: ReturnType<typeof setTimeout> | undefined;
  private pollSub: Subscription | null = null;

  constructor() {
    this.scoringApi.getScoringProfile().subscribe((profile) => {
      this.dims.set((profile.dimensions ?? []).map(toDimensionState));
      this.aiThreshold.set(profile.ai_threshold ?? 70);
      this.perRunCap.set(profile.per_run_cap ?? 200);
      this.loading.set(false);
      this.refreshEstimate();
    });
    this.loadPreviewJobs();
  }

  ngOnDestroy(): void {
    clearTimeout(this.thresholdTimer);
    this.pollSub?.unsubscribe();
  }

  onDimensionChanged(updated: DimensionState): void {
    this.dims.update((list) => list.map((d) => (d.key === updated.key ? updated : d)));
    this.saved.set(false);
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
      this.dims.set((profile.dimensions ?? []).map(toDimensionState));
      this.aiThreshold.set(profile.ai_threshold ?? 70);
      this.perRunCap.set(profile.per_run_cap ?? 200);
      this.saved.set(true);
      this.refreshEstimate();
    } finally {
      this.saving.set(false);
    }
  }

  protected refreshEstimate(): void {
    this.estimating.set(true);
    this.scoringApi.getAiEstimate().subscribe((est) => {
      this.aiEstimate.set(est);
      this.estimating.set(false);
    });
  }

  private persistThresholdAndEstimate(value: number): void {
    this.estimating.set(true);
    this.scoringApi.updateScoringProfile({ body: { ai_threshold: value } }).subscribe(() => this.refreshEstimate());
  }

  requestAiRun(): void {
    if (this.aiRunning() || this.startingAiRun()) return;
    this.aiRunError.set(null);
    this.loadingRunEstimate.set(true);
    this.scoringApi.getAiEstimate().subscribe((est) => {
      this.loadingRunEstimate.set(false);
      this.aiEstimate.set(est);
      this.showCostConfirm.set(true);
    });
  }

  cancelAiRun(): void {
    this.showCostConfirm.set(false);
  }

  confirmAiRun(): void {
    this.showCostConfirm.set(false);
    this.aiRunError.set(null);
    this.startingAiRun.set(true);
    this.scoringApi.runAiScoring().subscribe({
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
      .subscribe((progress) => {
        this.aiRunProgress.set(progress);
        if (progress.status === 'done' || progress.status === 'error') {
          this.pollSub?.unsubscribe();
          this.pollSub = null;
          this.refreshEstimate();
          this.loadPreviewJobs();
        }
      });
  }

  private loadPreviewJobs(): void {
    this.jobsApi.listJobs({ per_page: 50 }).subscribe((page) => {
      const ids = (page.items ?? [])
        .filter((j) => j.deterministic_score != null && j.id != null)
        .slice(0, PREVIEW_LIMIT)
        .map((j) => j.id as number);
      if (ids.length === 0) return;
      forkJoin(ids.map((id) => this.jobsApi.getJob({ job_id: id }))).subscribe((details) => {
        this.previewJobs.set(
          details
            .filter((d) => d.deterministic_breakdown != null && d.id != null)
            .map((d) => ({
              id: d.id as number,
              company: d.company ?? '',
              title: d.title ?? '',
              breakdown: d.deterministic_breakdown as Breakdown,
            })),
        );
      });
    });
  }
}
