/**
 * Job Inbox — search + posted-after filtered, infinite-scrolling list of discovered jobs from
 * GET /api/jobs (score badges, sort), plus Run-discovery and Run-AI-scoring actions with polling.
 */
import { ChangeDetectionStrategy, Component, ElementRef, OnDestroy, computed, effect, inject, signal, viewChild } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Router, RouterLink } from '@angular/router';
import { Subscription, switchMap, timer } from 'rxjs';
import { JobsService } from '../api/services/jobs.service';
import { DiscoveryService } from '../api/services/discovery.service';
import { ScoringService } from '../api/services/scoring.service';
import { JobListItem } from '../api/models/job-list-item';
import { ListJobs$Params } from '../api/fn/jobs/list-jobs';
import { RunProgress } from '../api/models/run-progress';
import { AiEstimate } from '../api/models/ai-estimate';
import { AiRunProgress } from '../api/models/ai-run-progress';
import { TagComponent } from '../ui/tag/tag.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';
import { ScoreBadgeComponent } from '../ui/score-badge/score-badge.component';
import { SelectComponent, SelectOption } from '../ui/select/select.component';
import { ButtonComponent } from '../ui/button/button.component';
import { CostConfirmDialogComponent } from '../ui/cost-confirm-dialog/cost-confirm-dialog.component';

type SortValue = NonNullable<ListJobs$Params['sort']>;

const SORT_OPTIONS: SelectOption[] = [
  { value: 'recent', label: 'Newest' },
  { value: 'deterministic_score', label: 'Score' },
  { value: 'ai_score', label: 'AI score' },
];

const SORT_DESCRIPTIONS: Record<SortValue, string> = {
  recent: 'newest first',
  deterministic_score: 'by score, highest first',
  ai_score: 'by AI score, highest first',
};

const SEARCH_DEBOUNCE_MS = 300;
const DISCOVERY_POLL_MS = 1500;
const AI_POLL_MS = 1500;
const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
const DISCOVERY_START_ERROR = 'Could not start discovery.';
const DISCOVERY_POLL_ERROR = 'Lost connection while checking discovery progress.';
const AI_ESTIMATE_ERROR = 'Could not load the AI cost estimate.';
const AI_RUN_ERROR = 'Could not start AI scoring.';
const AI_POLL_ERROR = 'Lost connection while checking AI scoring progress.';

@Component({
  selector: 'jae-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    TagComponent,
    EmptyStateComponent,
    SkeletonComponent,
    ScoreBadgeComponent,
    SelectComponent,
    ButtonComponent,
    CostConfirmDialogComponent,
  ],
  templateUrl: './inbox.component.html',
})
export class InboxComponent implements OnDestroy {
  private readonly api = inject(JobsService);
  private readonly discoveryApi = inject(DiscoveryService);
  private readonly scoringApi = inject(ScoringService);
  private readonly router = inject(Router);

  readonly items = signal<JobListItem[]>([]);
  readonly total = signal(0);
  readonly loading = signal(true);
  readonly loadingMore = signal(false);
  readonly sort = signal<SortValue>('recent');
  readonly q = signal('');
  readonly postedAfter = signal('');
  readonly sortOptions = SORT_OPTIONS;

  readonly countLabel = computed(() => {
    const total = this.total();
    return total === 1 ? '1 job' : `${total} jobs`;
  });

  readonly sortDescription = computed(() => SORT_DESCRIPTIONS[this.sort()]);

  readonly discoveryStarting = signal(false);
  readonly discoveryProgress = signal<RunProgress | null>(null);
  readonly discoveryError = signal<string | null>(null);
  readonly discoveryRunning = computed(() => this.discoveryProgress()?.status === 'running');

  readonly loadingEstimate = signal(false);
  readonly showCostConfirm = signal(false);
  readonly aiEstimate = signal<AiEstimate | null>(null);
  readonly aiStarting = signal(false);
  readonly aiProgress = signal<AiRunProgress | null>(null);
  readonly aiRunError = signal<string | null>(null);
  readonly aiRunning = computed(() => this.aiProgress()?.status === 'running');

  /** Sentinel for infinite scroll — observed while the loaded list (non-empty) branch is rendered. */
  readonly sentinel = viewChild<ElementRef<HTMLElement>>('sentinel');

  private page = 1;
  private searchTimer: ReturnType<typeof setTimeout> | undefined;
  private discoveryPollSub: Subscription | null = null;
  private aiPollSub: Subscription | null = null;
  private sentinelObserver: IntersectionObserver | null = null;

  constructor() {
    this.fetchPage(1);

    effect(() => {
      const el = this.sentinel()?.nativeElement;
      this.sentinelObserver?.disconnect();
      this.sentinelObserver = null;
      if (el && typeof IntersectionObserver !== 'undefined') {
        this.sentinelObserver = new IntersectionObserver((entries) => {
          if (entries.some((entry) => entry.isIntersecting)) this.loadMore();
        });
        this.sentinelObserver.observe(el);
      }
    });
  }

  ngOnDestroy(): void {
    clearTimeout(this.searchTimer);
    this.discoveryPollSub?.unsubscribe();
    this.aiPollSub?.unsubscribe();
    this.sentinelObserver?.disconnect();
  }

  onSearchInput(value: string): void {
    this.q.set(value);
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.resetAndFetch(), SEARCH_DEBOUNCE_MS);
  }

  onDateChange(value: string): void {
    this.postedAfter.set(value);
    this.resetAndFetch();
  }

  clearDateFilter(): void {
    if (!this.postedAfter()) return;
    this.postedAfter.set('');
    this.resetAndFetch();
  }

  onSortChange(value: string): void {
    this.sort.set(value as SortValue);
    this.resetAndFetch();
  }

  loadMore(): void {
    if (this.loading() || this.loadingMore()) return;
    if (this.items().length >= this.total()) return;
    this.fetchPage(this.page + 1);
  }

  goToJob(id: number | undefined): void {
    if (id == null) return;
    void this.router.navigate(['/jobs', id]);
  }

  runDiscovery(): void {
    if (this.discoveryRunning() || this.discoveryStarting()) return;
    this.discoveryError.set(null);
    this.discoveryStarting.set(true);
    this.discoveryApi.startDiscoveryRun().subscribe({
      next: (res) => {
        this.discoveryStarting.set(false);
        this.discoveryProgress.set({ status: 'running', done: 0, total: 0, stage: 'starting' });
        this.pollDiscovery(res.token ?? '');
      },
      error: () => {
        this.discoveryStarting.set(false);
        this.discoveryError.set(DISCOVERY_START_ERROR);
      },
    });
  }

  requestAiScoring(): void {
    if (this.aiRunning() || this.aiStarting()) return;
    this.aiRunError.set(null);
    this.loadingEstimate.set(true);
    this.scoringApi.getAiEstimate().subscribe({
      next: (est) => {
        this.loadingEstimate.set(false);
        this.aiEstimate.set(est);
        this.showCostConfirm.set(true);
      },
      error: () => {
        this.loadingEstimate.set(false);
        this.aiRunError.set(AI_ESTIMATE_ERROR);
      },
    });
  }

  cancelAiRun(): void {
    this.showCostConfirm.set(false);
  }

  confirmAiRun(): void {
    this.showCostConfirm.set(false);
    this.aiRunError.set(null);
    this.aiStarting.set(true);
    // Pass the count confirmed in the dialog through, closing the estimate->run TOCTOU window
    // (mirrors ScoringSettingsComponent.confirmAiRun).
    const expectedCount = this.aiEstimate()?.capped ?? 0;
    this.scoringApi.runAiScoring({ body: { expected_count: expectedCount } }).subscribe({
      next: (res) => {
        this.aiStarting.set(false);
        this.aiProgress.set({ status: 'running', done: 0, total: 0, stage: 'starting' });
        this.pollAiRun(res.token ?? '');
      },
      error: (err: HttpErrorResponse) => {
        this.aiStarting.set(false);
        this.aiRunError.set(err.status === 422 ? NO_KEY_MESSAGE : AI_RUN_ERROR);
      },
    });
  }

  private pollDiscovery(token: string): void {
    this.discoveryPollSub?.unsubscribe();
    this.discoveryPollSub = timer(0, DISCOVERY_POLL_MS)
      .pipe(switchMap(() => this.discoveryApi.getDiscoveryRunProgress({ token })))
      .subscribe({
        next: (progress) => {
          this.discoveryProgress.set(progress);
          if (progress.status === 'done' || progress.status === 'error') {
            this.discoveryPollSub?.unsubscribe();
            this.discoveryPollSub = null;
            this.resetAndFetch();
          }
        },
        error: () => {
          this.discoveryPollSub?.unsubscribe();
          this.discoveryPollSub = null;
          this.discoveryProgress.set(null);
          this.discoveryError.set(DISCOVERY_POLL_ERROR);
        },
      });
  }

  private pollAiRun(token: string): void {
    this.aiPollSub?.unsubscribe();
    this.aiPollSub = timer(0, AI_POLL_MS)
      .pipe(switchMap(() => this.scoringApi.getAiRunProgress({ token })))
      .subscribe({
        next: (progress) => {
          this.aiProgress.set(progress);
          if (progress.status === 'done' || progress.status === 'error') {
            this.aiPollSub?.unsubscribe();
            this.aiPollSub = null;
            this.resetAndFetch();
          }
        },
        error: () => {
          this.aiPollSub?.unsubscribe();
          this.aiPollSub = null;
          this.aiProgress.set(null);
          this.aiRunError.set(AI_POLL_ERROR);
        },
      });
  }

  private resetAndFetch(): void {
    this.page = 1;
    this.items.set([]);
    this.fetchPage(1);
  }

  private fetchPage(page: number): void {
    const isFirst = page === 1;
    if (isFirst) {
      this.loading.set(true);
    } else {
      this.loadingMore.set(true);
    }
    const params: ListJobs$Params = { page, sort: this.sort() };
    const q = this.q().trim();
    if (q) params.q = q;
    if (this.postedAfter()) params.posted_after = this.postedAfter();

    this.api.listJobs(params).subscribe((res) => {
      const newItems = res.items ?? [];
      this.items.update((current) => (isFirst ? newItems : [...current, ...newItems]));
      this.total.set(res.total ?? this.items().length);
      this.page = page;
      this.loading.set(false);
      this.loadingMore.set(false);
    });
  }
}
