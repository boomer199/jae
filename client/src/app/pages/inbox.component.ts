/**
 * Job Inbox — read-only list of discovered jobs from GET /api/jobs, with a deterministic +
 * AI score badge per row and a sort control (newest / score / AI score); clicking a row opens
 * the read-only job detail at /jobs/:id.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { JobsService } from '../api/services/jobs.service';
import { JobListItem } from '../api/models/job-list-item';
import { ListJobs$Params } from '../api/fn/jobs/list-jobs';
import { TagComponent } from '../ui/tag/tag.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';
import { ScoreBadgeComponent } from '../ui/score-badge/score-badge.component';
import { SelectComponent, SelectOption } from '../ui/select/select.component';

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

@Component({
  selector: 'jae-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, TagComponent, EmptyStateComponent, SkeletonComponent, ScoreBadgeComponent, SelectComponent],
  templateUrl: './inbox.component.html',
})
export class InboxComponent {
  private readonly api = inject(JobsService);
  private readonly router = inject(Router);

  readonly jobs = signal<JobListItem[]>([]);
  readonly total = signal(0);
  readonly loading = signal(true);
  readonly sort = signal<SortValue>('recent');
  readonly sortOptions = SORT_OPTIONS;

  readonly countLabel = computed(() => {
    const total = this.total();
    return total === 1 ? '1 job' : `${total} jobs`;
  });

  readonly sortDescription = computed(() => SORT_DESCRIPTIONS[this.sort()]);

  constructor() {
    this.fetch();
  }

  onSortChange(value: string): void {
    this.sort.set(value as SortValue);
    this.fetch();
  }

  goToJob(id: number | undefined): void {
    if (id == null) return;
    void this.router.navigate(['/jobs', id]);
  }

  private fetch(): void {
    this.loading.set(true);
    this.api.listJobs({ sort: this.sort(), page: 1 }).subscribe((page) => {
      this.jobs.set(page.items ?? []);
      this.total.set(page.total ?? (page.items ?? []).length);
      this.loading.set(false);
    });
  }
}
