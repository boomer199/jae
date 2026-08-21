/**
 * Job Inbox — a keyboard-first triage surface over GET /api/jobs: review-status tabs, per-row +
 * bulk Track/Reject, search/structured filters (title/location/source/score/date)/sort/infinite-
 * scroll, plus Run-discovery/Run-AI-scoring actions with polling.
 */
import { ChangeDetectionStrategy, Component, ElementRef, HostListener, OnDestroy, computed, effect, inject, signal, viewChild } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Router, RouterLink } from '@angular/router';
import { Subscription, switchMap, timer } from 'rxjs';
import { JobsService } from '../api/services/jobs.service';
import { DiscoveryService } from '../api/services/discovery.service';
import { ScoringService } from '../api/services/scoring.service';
import { TriageService } from '../api/services/triage.service';
import { JobListItem } from '../api/models/job-list-item';
import { ListJobs$Params } from '../api/fn/jobs/list-jobs';
import { RunProgress } from '../api/models/run-progress';
import { AiEstimate } from '../api/models/ai-estimate';
import { AiRunProgress } from '../api/models/ai-run-progress';
import { TagComponent } from '../ui/tag/tag.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';
import { SelectComponent, SelectOption } from '../ui/select/select.component';
import { ButtonComponent } from '../ui/button/button.component';
import { CostConfirmDialogComponent } from '../ui/cost-confirm-dialog/cost-confirm-dialog.component';
import { StarButtonComponent } from '../ui/star-button/star-button.component';
import { FavoritesStoreService } from './favorites-store.service';
import { InboxPrefsService, InboxSort, InboxReviewStatus } from './inbox-prefs.service';

type SortValue = InboxSort;
type ReviewStatus = InboxReviewStatus;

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

const REVIEW_STATUS_OPTIONS: { value: ReviewStatus; label: string }[] = [
  { value: 'new', label: 'New' },
  { value: 'tracked', label: 'Tracked' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'all', label: 'All' },
];

const SEARCH_DEBOUNCE_MS = 300;
const DISCOVERY_POLL_MS = 1500;
const AI_POLL_MS = 1500;
const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
const DISCOVERY_START_ERROR = 'Could not start discovery.';
const DISCOVERY_POLL_ERROR = 'Lost connection while checking discovery progress.';
const AI_ESTIMATE_ERROR = 'Could not load the AI cost estimate.';
const AI_RUN_ERROR = 'Could not start AI scoring.';
const AI_POLL_ERROR = 'Lost connection while checking AI scoring progress.';
const LIST_JOBS_ERROR = 'Could not load jobs — try adjusting your filters.';

/** Empty input clears the score filter. Non-numeric input also clears it; anything else is
 * rounded and clamped to [0, 100] so it can never trip the backend's integer range validation. */
function parseScoreInput(value: string): number | null {
  if (value === '') return null;
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return Math.min(100, Math.max(0, Math.round(n)));
}

@Component({
  selector: 'jae-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    TagComponent,
    EmptyStateComponent,
    SkeletonComponent,
    SelectComponent,
    ButtonComponent,
    CostConfirmDialogComponent,
    StarButtonComponent,
  ],
  templateUrl: './inbox.component.html',
})
export class InboxComponent implements OnDestroy {
  private readonly api = inject(JobsService);
  private readonly discoveryApi = inject(DiscoveryService);
  private readonly scoringApi = inject(ScoringService);
  private readonly triageApi = inject(TriageService);
  private readonly router = inject(Router);
  protected readonly favoritesStore = inject(FavoritesStoreService);
  private readonly prefs = inject(InboxPrefsService);

  /** Seeds the filter/search/sort signals below from the root prefs service so a return visit
   * (navigate to a posting and back) restores exactly the view the user left. */
  private readonly initial = this.prefs.snapshot();

  readonly items = signal<JobListItem[]>([]);
  // Whether the server has another page beyond what's loaded (replaces an exact total — the
  // backend no longer runs a full COUNT to produce the inbox list; see JobsPageSchema.has_more).
  readonly hasMore = signal(false);
  readonly loading = signal(true);
  readonly loadingMore = signal(false);
  readonly listError = signal<string | null>(null);
  readonly sort = signal<SortValue>(this.initial.sort);
  readonly q = signal(this.initial.q);
  readonly title = signal(this.initial.title);
  readonly location = signal(this.initial.location);
  readonly sourceType = signal(this.initial.sourceType);
  readonly minDeterministicScore = signal<number | null>(this.initial.minDeterministicScore);
  readonly minAiScore = signal<number | null>(this.initial.minAiScore);
  readonly postedAfter = signal(this.initial.postedAfter);
  readonly favoritesOnly = signal(this.initial.favoritesOnly);
  readonly hasActiveFilters = computed(
    () =>
      !!this.title() ||
      !!this.location() ||
      !!this.sourceType() ||
      this.minDeterministicScore() != null ||
      this.minAiScore() != null ||
      !!this.postedAfter() ||
      this.favoritesOnly(),
  );
  /** Count of active structured filters (search q is a separate toolbar control), shown on the
   * Filters toggle so the collapsed panel still advertises how many facets are narrowing the list. */
  readonly activeFilterCount = computed(() => {
    let n = 0;
    if (this.title()) n++;
    if (this.location()) n++;
    if (this.sourceType()) n++;
    if (this.minDeterministicScore() != null) n++;
    if (this.minAiScore() != null) n++;
    if (this.postedAfter()) n++;
    if (this.favoritesOnly()) n++;
    return n;
  });
  /** True when the list is narrowed by search or any filter — drives the filter-aware empty state. */
  readonly isFiltered = computed(() => this.hasActiveFilters() || this.q().trim().length > 0);
  /** Collapsed by default so the toolbar stays quiet; the Filters toggle opens the panel. */
  readonly filtersOpen = signal(false);
  readonly sortOptions = SORT_OPTIONS;
  readonly reviewStatus = signal<ReviewStatus>(this.initial.reviewStatus);
  readonly reviewStatusOptions = REVIEW_STATUS_OPTIONS;

  readonly emptyTitle = computed(() => {
    if (this.isFiltered()) return 'No matching jobs';
    switch (this.reviewStatus()) {
      case 'tracked':
        return 'No tracked jobs';
      case 'rejected':
        return 'No rejected jobs';
      case 'all':
        return 'No jobs yet';
      default:
        return 'No new jobs';
    }
  });
  readonly emptyMessage = computed(() => {
    if (this.isFiltered()) return 'No jobs match your current search and filters. Try loosening them.';
    switch (this.reviewStatus()) {
      case 'tracked':
        return 'Jobs you track from the inbox collect here.';
      case 'rejected':
        return 'Jobs you reject collect here.';
      default:
        return 'Nothing has been discovered yet. Add or run a data source to start filling your inbox.';
    }
  });

  /** Index into items() that keyboard j/k moves; -1 means nothing is focused yet. */
  readonly focusedIndex = signal(-1);
  /** Job ids currently checked for bulk Track/Reject. */
  readonly selected = signal<Set<number>>(new Set());
  readonly allSelected = computed(() => {
    const ids = this.selectableIds();
    return ids.length > 0 && ids.every((id) => this.selected().has(id));
  });

  readonly countLabel = computed(() => {
    const n = this.items().length;
    // The exact total isn't fetched anymore; show the loaded count with a "+" when more remain.
    const suffix = this.hasMore() ? '+' : '';
    return `${n === 1 ? '1 job' : `${n} jobs`}${suffix}`;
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
  private readonly filterTimers: Partial<Record<string, ReturnType<typeof setTimeout>>> = {};
  private discoveryPollSub: Subscription | null = null;
  private aiPollSub: Subscription | null = null;
  private sentinelObserver: IntersectionObserver | null = null;

  constructor() {
    this.fetchPage(1);
    this.favoritesStore.ensureLoaded();

    // Mirror every filter/search/sort/review-status change into the root prefs service, so the
    // next mount (return from a posting) re-seeds from it. Reads all signals => re-runs on any change.
    effect(() => {
      this.prefs.set({
        sort: this.sort(),
        q: this.q(),
        title: this.title(),
        location: this.location(),
        sourceType: this.sourceType(),
        minDeterministicScore: this.minDeterministicScore(),
        minAiScore: this.minAiScore(),
        postedAfter: this.postedAfter(),
        favoritesOnly: this.favoritesOnly(),
        reviewStatus: this.reviewStatus(),
      });
    });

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
    for (const timer of Object.values(this.filterTimers)) clearTimeout(timer);
    this.discoveryPollSub?.unsubscribe();
    this.aiPollSub?.unsubscribe();
    this.sentinelObserver?.disconnect();
  }

  onSearchInput(value: string): void {
    this.q.set(value);
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.resetAndFetch(), SEARCH_DEBOUNCE_MS);
  }

  onTitleInput(value: string): void {
    this.title.set(value);
    this.debounceFilter('title');
  }

  onLocationInput(value: string): void {
    this.location.set(value);
    this.debounceFilter('location');
  }

  onSourceTypeInput(value: string): void {
    this.sourceType.set(value);
    this.debounceFilter('sourceType');
  }

  onMinDeterministicScoreInput(value: string): void {
    this.minDeterministicScore.set(parseScoreInput(value));
    this.debounceFilter('minDeterministicScore');
  }

  onMinAiScoreInput(value: string): void {
    this.minAiScore.set(parseScoreInput(value));
    this.debounceFilter('minAiScore');
  }

  onDateChange(value: string): void {
    this.postedAfter.set(value);
    this.resetAndFetch();
  }

  onFavoritesOnlyChange(checked: boolean): void {
    this.favoritesOnly.set(checked);
    this.resetAndFetch();
  }

  clearFilters(): void {
    if (!this.hasActiveFilters()) return;
    for (const timer of Object.values(this.filterTimers)) clearTimeout(timer);
    this.title.set('');
    this.location.set('');
    this.sourceType.set('');
    this.minDeterministicScore.set(null);
    this.minAiScore.set(null);
    this.postedAfter.set('');
    this.favoritesOnly.set(false);
    this.resetAndFetch();
  }

  toggleFilters(): void {
    this.filtersOpen.update((open) => !open);
  }

  /** Empty-state reset: clears the search box AND every structured filter, then refetches. */
  clearFiltersAndSearch(): void {
    clearTimeout(this.searchTimer);
    for (const timer of Object.values(this.filterTimers)) clearTimeout(timer);
    this.q.set('');
    this.title.set('');
    this.location.set('');
    this.sourceType.set('');
    this.minDeterministicScore.set(null);
    this.minAiScore.set(null);
    this.postedAfter.set('');
    this.favoritesOnly.set(false);
    this.resetAndFetch();
  }

  retryLoad(): void {
    this.resetAndFetch();
  }

  onSortChange(value: string): void {
    this.sort.set(value as SortValue);
    this.resetAndFetch();
  }

  onReviewStatusChange(value: ReviewStatus): void {
    if (this.reviewStatus() === value) return;
    this.reviewStatus.set(value);
    this.selected.set(new Set());
    this.focusedIndex.set(-1);
    this.resetAndFetch();
  }

  loadMore(): void {
    if (this.loading() || this.loadingMore()) return;
    if (!this.hasMore()) return;
    this.fetchPage(this.page + 1);
  }

  goToJob(id: number | undefined): void {
    if (id == null) return;
    void this.router.navigate(['/jobs', id]);
  }

  isSelected(id: number | undefined): boolean {
    return id != null && this.selected().has(id);
  }

  /** A row shows its score in ink (vs. a muted dash) only when a real number is present. */
  hasScore(score: number | null | undefined): boolean {
    return score !== null && score !== undefined;
  }

  toggleSelect(id: number | undefined, checked: boolean): void {
    if (id == null) return;
    this.selected.update((current) => {
      const next = new Set(current);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  toggleSelectAll(): void {
    this.selected.set(this.allSelected() ? new Set() : new Set(this.selectableIds()));
  }

  /** Track a single job — optimistically removes the row, reverting it in place on error. */
  track(jobId: number | undefined): void {
    if (jobId == null) return;
    const removed = this.removeOptimistically(jobId);
    if (!removed) return;
    this.triageApi.trackJob({ job_id: jobId }).subscribe({
      error: () => this.restore(removed.index, removed.item),
    });
  }

  /** Reject a single job — optimistically removes the row, reverting it in place on error. */
  reject(jobId: number | undefined): void {
    if (jobId == null) return;
    const removed = this.removeOptimistically(jobId);
    if (!removed) return;
    this.triageApi.rejectJob({ job_id: jobId }).subscribe({
      error: () => this.restore(removed.index, removed.item),
    });
  }

  /** Toggles the favorite/star state for a row's company. The JobListItem API doesn't expose the
   * job's job_source_id, so the favorite is keyed on company name alone from this surface. */
  toggleFavorite(company: string | undefined): void {
    if (!company) return;
    void this.favoritesStore.toggle(company);
  }

  trackSelected(): void {
    for (const id of this.selected()) this.track(id);
  }

  rejectSelected(): void {
    for (const id of this.selected()) this.reject(id);
  }

  @HostListener('window:keydown', ['$event'])
  onKeydown(event: KeyboardEvent): void {
    if (this.isTypingTarget()) return;
    const items = this.items();
    if (items.length === 0) return;

    switch (event.key.toLowerCase()) {
      case 'j':
        this.moveFocus(1);
        break;
      case 'k':
        this.moveFocus(-1);
        break;
      case 't':
        this.track(items[this.focusedIndex()]?.id);
        break;
      case 'r':
        this.reject(items[this.focusedIndex()]?.id);
        break;
      case 'o':
        this.goToJob(items[this.focusedIndex()]?.id);
        break;
      default:
        return;
    }
    event.preventDefault();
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

  private debounceFilter(key: string): void {
    clearTimeout(this.filterTimers[key]);
    this.filterTimers[key] = setTimeout(() => this.resetAndFetch(), SEARCH_DEBOUNCE_MS);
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
    const params: ListJobs$Params = { page, sort: this.sort(), review_status: this.reviewStatus() };
    const q = this.q().trim();
    if (q) params.q = q;
    const title = this.title().trim();
    if (title) params.title = title;
    const location = this.location().trim();
    if (location) params.location = location;
    const sourceType = this.sourceType().trim();
    if (sourceType) params.source_type = sourceType;
    if (this.minDeterministicScore() != null) params.min_deterministic_score = this.minDeterministicScore()!;
    if (this.minAiScore() != null) params.min_ai_score = this.minAiScore()!;
    if (this.postedAfter()) params.posted_after = this.postedAfter();
    if (this.favoritesOnly()) params.favorites_only = true;

    this.api.listJobs(params).subscribe({
      next: (res) => {
        this.listError.set(null);
        const newItems = res.items ?? [];
        this.items.update((current) => (isFirst ? newItems : [...current, ...newItems]));
        this.hasMore.set(res.has_more ?? false);
        this.page = page;
        this.loading.set(false);
        this.loadingMore.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.loadingMore.set(false);
        this.listError.set(LIST_JOBS_ERROR);
      },
    });
  }

  private selectableIds(): number[] {
    return this.items()
      .map((job) => job.id)
      .filter((id): id is number => id != null);
  }

  private removeOptimistically(jobId: number): { index: number; item: JobListItem } | null {
    const items = this.items();
    const index = items.findIndex((job) => job.id === jobId);
    if (index === -1) return null;
    const item = items[index];
    this.items.update((current) => current.filter((job) => job.id !== jobId));
    this.selected.update((current) => {
      if (!current.has(jobId)) return current;
      const next = new Set(current);
      next.delete(jobId);
      return next;
    });
    this.focusedIndex.update((idx) => Math.min(idx, this.items().length - 1));
    return { index, item };
  }

  private restore(index: number, item: JobListItem): void {
    this.items.update((current) => {
      const next = [...current];
      next.splice(Math.min(index, next.length), 0, item);
      return next;
    });
  }

  private moveFocus(delta: number): void {
    const len = this.items().length;
    this.focusedIndex.update((idx) => Math.min(len - 1, Math.max(0, idx + delta)));
  }

  private isTypingTarget(): boolean {
    const el = document.activeElement as HTMLElement | null;
    if (!el) return false;
    const tag = el.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
  }
}
