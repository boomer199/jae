/**
 * Dashboard page — post-login "morning briefing": counts, top job matches, follow-ups due,
 * contact reminders due, pipeline health, and background-spend budget, fetched from
 * GET /api/dashboard on load.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { DashboardService } from '../api/services/dashboard.service';
import { Dashboard } from '../api/models/dashboard';
import { StatTileComponent } from '../ui/stat-tile/stat-tile.component';
import { ScoreBadgeComponent } from '../ui/score-badge/score-badge.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';

const LOAD_ERROR_MESSAGE = "Couldn't load your dashboard.";

function usd(value: number | undefined): string {
  return `$${(value ?? 0).toFixed(2)}`;
}

function plural(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`;
}

function kindLabel(kind: string | undefined): string {
  return (kind ?? '').replace(/_/g, ' ') || 'follow-up';
}

@Component({
  selector: 'jae-dashboard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, StatTileComponent, ScoreBadgeComponent, EmptyStateComponent, SkeletonComponent],
  templateUrl: './dashboard.component.html',
})
export class DashboardComponent {
  private readonly api = inject(DashboardService);

  readonly data = signal<Dashboard | null>(null);
  readonly loading = signal(true);
  readonly loadError = signal<string | null>(null);

  readonly counts = computed(() => this.data()?.counts);
  readonly topMatches = computed(() => this.data()?.top_matches ?? []);
  readonly staleApplications = computed(() => this.data()?.stale_applications ?? []);
  readonly followupsDue = computed(() => this.data()?.followups_due ?? []);
  readonly remindersDue = computed(() => this.data()?.reminders_due ?? []);
  readonly pipeline = computed(() => this.data()?.pipeline ?? []);
  readonly budget = computed(() => this.data()?.budget ?? null);

  readonly pipelineTotal = computed(() => this.pipeline().reduce((sum, stage) => sum + (stage.count ?? 0), 0));

  /** The application funnel = the open-group (active) stages in order. */
  readonly funnel = computed(() => this.pipeline().filter((s) => s.group !== 'closed'));
  readonly funnelMax = computed(() => Math.max(1, ...this.funnel().map((s) => s.count ?? 0)));

  /** Whether the "needs attention" section has anything to show. */
  readonly needsAttention = computed(
    () =>
      this.staleApplications().length > 0 ||
      this.followupsDue().length > 0 ||
      this.remindersDue().length > 0 ||
      (this.counts()?.emails_unread ?? 0) > 0,
  );

  readonly summary = computed(() => {
    const c = this.counts();
    return `${plural(c?.new_jobs ?? 0, 'new job')} to review · ${plural(c?.followups_due ?? 0, 'follow-up')} due`;
  });

  readonly budgetPct = computed(() => {
    const cap = this.budget()?.budget_usd ?? 0;
    if (cap <= 0) return 0;
    return Math.min(100, Math.round(((this.budget()?.month_to_date_usd ?? 0) / cap) * 100));
  });

  constructor() {
    this.api.getDashboard().subscribe({
      next: (dashboard) => {
        this.data.set(dashboard);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.loadError.set(LOAD_ERROR_MESSAGE);
      },
    });
  }

  formatDue(iso: string | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  followupLabel(kind: string | undefined): string {
    return kindLabel(kind);
  }

  usd(value: number | undefined): string {
    return usd(value);
  }
}
