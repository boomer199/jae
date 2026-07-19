/**
 * Job Inbox — read-only list of discovered jobs from GET /api/jobs, with a deterministic +
 * AI score badge per row; clicking a row opens the read-only job detail at /jobs/:id.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { JobsService } from '../api/services/jobs.service';
import { JobListItem } from '../api/models/job-list-item';
import { TagComponent } from '../ui/tag/tag.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';
import { ScoreBadgeComponent } from '../ui/score-badge/score-badge.component';

@Component({
  selector: 'jae-inbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, TagComponent, EmptyStateComponent, SkeletonComponent, ScoreBadgeComponent],
  templateUrl: './inbox.component.html',
})
export class InboxComponent {
  private readonly api = inject(JobsService);
  private readonly router = inject(Router);

  readonly jobs = signal<JobListItem[]>([]);
  readonly total = signal(0);
  readonly loading = signal(true);

  readonly countLabel = computed(() => {
    const total = this.total();
    return total === 1 ? '1 job' : `${total} jobs`;
  });

  constructor() {
    this.api.listJobs().subscribe((page) => {
      this.jobs.set(page.items ?? []);
      this.total.set(page.total ?? (page.items ?? []).length);
      this.loading.set(false);
    });
  }

  goToJob(id: number | undefined): void {
    if (id == null) return;
    void this.router.navigate(['/jobs', id]);
  }
}
