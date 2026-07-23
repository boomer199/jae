/**
 * Job detail — read-only view of one discovered posting: full description, the deterministic
 * per-dimension breakdown, and the AI explanation/strengths/concerns/flags (empty states when
 * unscored). Triage actions (Track/Reject) are Phase 4.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { JobsService } from '../../api/services/jobs.service';
import { JobDetail } from '../../api/models/job-detail';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { StarButtonComponent } from '../../ui/star-button/star-button.component';
import { FavoritesStoreService } from '../favorites-store.service';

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

function humanize(key: string): string {
  const spaced = key.replace(/_/g, ' ');
  return spaced.length > 0 ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : spaced;
}

interface BreakdownRow {
  key: string;
  label: string;
  raw: number;
  weight: number;
}

@Component({
  selector: 'jae-job-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, ScoreBadgeComponent, TagComponent, SkeletonComponent, EmptyStateComponent, StarButtonComponent],
  templateUrl: './job-detail.component.html',
})
export class JobDetailComponent {
  private readonly api = inject(JobsService);
  private readonly route = inject(ActivatedRoute);
  protected readonly favoritesStore = inject(FavoritesStoreService);

  readonly job = signal<JobDetail | null>(null);
  readonly loading = signal(true);
  readonly notFound = signal(false);

  readonly breakdownRows = computed<BreakdownRow[]>(() => {
    const breakdown = this.job()?.deterministic_breakdown;
    if (!breakdown) return [];
    // "_gate" is a reserved top-level entry (required-dimension gate/banding metadata), not a
    // per-dimension score -- shaped differently, so it's excluded from the per-dimension rows.
    return Object.entries(breakdown)
      .filter(([key]) => key !== '_gate')
      .map(([key, entry]) => {
        const e = (entry ?? {}) as { raw?: number; weight?: number };
        return {
          key,
          label: DIMENSION_LABELS[key] ?? humanize(key),
          raw: e.raw ?? 0,
          weight: e.weight ?? 0,
        };
      });
  });

  readonly hasAiResult = computed(() => {
    const job = this.job();
    return !!job && (job.ai_score != null || !!job.ai_explanation);
  });

  constructor() {
    this.favoritesStore.ensureLoaded();
    const id = Number(this.route.snapshot.paramMap.get('id'));
    if (!id) {
      this.loading.set(false);
      this.notFound.set(true);
      return;
    }
    this.api.getJob({ job_id: id }).subscribe({
      next: (job) => {
        this.job.set(job);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.notFound.set(true);
      },
    });
  }

  /** Toggles the favorite/star state for this job's company. JobDetail doesn't expose
   * job_source_id, so the favorite is keyed on company name alone from this surface. */
  toggleFavorite(company: string | undefined): void {
    if (!company) return;
    void this.favoritesStore.toggle(company);
  }
}
