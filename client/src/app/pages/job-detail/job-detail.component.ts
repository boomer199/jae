/**
 * Job detail — read-only view of one discovered posting: full description, the deterministic
 * per-dimension breakdown, the AI explanation/strengths/concerns/flags (empty states when
 * unscored), and the materials panel with transparent auto-track-then-generate for untracked jobs.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { JobsService } from '../../api/services/jobs.service';
import { TriageService } from '../../api/services/triage.service';
import { ApplicationsService } from '../../api/services/applications.service';
import { JobDetail } from '../../api/models/job-detail';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { CardComponent } from '../../ui/card/card.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { StarButtonComponent } from '../../ui/star-button/star-button.component';
import { FavoritesStoreService } from '../favorites-store.service';
import { MaterialsPanelComponent } from '../application-detail/materials-panel.component';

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

/**
 * Deep-links a company to its levels.fyi salaries page. The slug is the company name with
 * diacritics and punctuation stripped and whitespace collapsed to hyphens; a blank/missing
 * company yields null (the compensation section is then hidden rather than linking nowhere).
 */
export function companyLevelsFyiUrl(company: string | null | undefined): string | null {
  const slug = (company ?? '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, '')
    .trim()
    .replace(/[\s-]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return slug ? `https://www.levels.fyi/companies/${slug}/salaries` : null;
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
  imports: [
    RouterLink,
    ScoreBadgeComponent,
    TagComponent,
    CardComponent,
    SkeletonComponent,
    EmptyStateComponent,
    StarButtonComponent,
    MaterialsPanelComponent,
  ],
  templateUrl: './job-detail.component.html',
})
export class JobDetailComponent {
  private readonly api = inject(JobsService);
  private readonly triageApi = inject(TriageService);
  private readonly applicationsApi = inject(ApplicationsService);
  private readonly route = inject(ActivatedRoute);
  protected readonly favoritesStore = inject(FavoritesStoreService);

  readonly job = signal<JobDetail | null>(null);
  readonly loading = signal(true);
  readonly notFound = signal(false);

  /** Known once the job is loaded already-tracked (looked up, no track call) or after this page
   * auto-tracks it as the front half of a Generate click. */
  readonly applicationId = signal<number | null>(null);
  /** Set only when THIS page performed the auto-track, for the transient "Tracked ✓" note. */
  readonly justTracked = signal(false);

  private jobId = 0;

  /** Passed to the materials panel: resolves to the existing applicationId, or tracks the job
   * first (mirrors inbox triage's Track) and resolves to the newly created one. Bound as a field
   * so its `this` stays the component instance when passed by reference into the template. */
  readonly resolveApplicationId = async (): Promise<number> => {
    const existing = this.applicationId();
    if (existing != null) return existing;
    const application = await firstValueFrom(this.triageApi.trackJob({ job_id: this.jobId }));
    if (application.id == null) throw new Error('trackJob did not return an application id');
    this.applicationId.set(application.id);
    this.justTracked.set(true);
    return application.id;
  };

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

  /** levels.fyi salaries deep-link for this posting's company, or null when the company is blank
   * (the compensation section hides itself in that case). */
  readonly levelsFyiUrl = computed(() => companyLevelsFyiUrl(this.job()?.company));

  /** Localized date for the quiet metadata rail; '—' for a missing/unparseable timestamp. */
  formatDate(iso: string | null | undefined): string {
    if (!iso) return '—';
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString();
  }

  /** Clamps a deterministic raw score to a 0–100 bar width for the breakdown meter. */
  barWidth(raw: number): number {
    return Math.max(0, Math.min(100, raw));
  }

  constructor() {
    this.favoritesStore.ensureLoaded();
    const id = Number(this.route.snapshot.paramMap.get('id'));
    if (!id) {
      this.loading.set(false);
      this.notFound.set(true);
      return;
    }
    this.jobId = id;
    this.api.getJob({ job_id: id }).subscribe({
      next: (job) => {
        this.job.set(job);
        this.loading.set(false);
        if (job.review_status === 'tracked') this.lookupTrackedApplicationId();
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

  /** For a job already marked tracked, finds its Application id up front so the materials panel
   * mounts already-resolved and Generate never calls trackJob (no redundant re-track). */
  private lookupTrackedApplicationId(): void {
    this.applicationsApi.listApplications().subscribe({
      next: (apps) => {
        const match = apps.find((a) => a.job?.id === this.jobId);
        if (match?.id != null) this.applicationId.set(match.id);
      },
      error: () => {
        // Falls back to the resolveApplicationId track-on-generate path in the materials panel.
      },
    });
  }
}
