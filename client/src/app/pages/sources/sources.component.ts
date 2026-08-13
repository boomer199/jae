/**
 * Data Sources page — collapsible tier-grouped source health/yields, a Run
 * discovery action that starts a background run and polls its progress, and history.
 */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { Subscription, switchMap, timer } from 'rxjs';
import { SourcesService } from '../../api/services/sources.service';
import { DiscoveryService } from '../../api/services/discovery.service';
import { Source } from '../../api/models/source';
import { SourceLatest } from '../../api/models/source-latest';
import { ImportRun } from '../../api/models/import-run';
import { RunProgress } from '../../api/models/run-progress';
import { ButtonComponent } from '../../ui/button/button.component';
import { StatTileComponent } from '../../ui/stat-tile/stat-tile.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { SourceRowComponent } from './source-row.component';
import { RunProgressComponent } from './run-progress.component';
import { SourceSuggestionsComponent } from './source-suggestions.component';

const TIER_BY_TYPE: Record<string, string> = {
  greenhouse: 'Standard ATS',
  lever: 'Standard ATS',
  ashby: 'Standard ATS',
  gem: 'Standard ATS',
  smartrecruiters: 'Standard ATS',
  workday: 'Gated',
  eightfold: 'Gated',
  phenom: 'Gated',
  vc_board: 'VC',
  direct: 'Direct',
  muse: 'Aggregators',
  remotive: 'Aggregators',
  remoteok: 'Aggregators',
  hn: 'Aggregators',
  simplify: 'Aggregators',
};

const TIER_ORDER = ['Standard ATS', 'Gated', 'VC', 'Direct', 'Aggregators', 'Other'];

const DAY_MS = 24 * 60 * 60 * 1000;
const POLL_MS = 1500;

interface TierHealth {
  ok: number;
  partial: number;
  error: number;
  unknown: number;
}

interface TierGroup {
  tier: string;
  sources: Source[];
  health: TierHealth;
}

interface RunTotals {
  fetched: number;
  added: number;
  duplicates: number;
  errors: number;
}

const latestOf = (source: Source): SourceLatest => (source.latest ?? {}) as SourceLatest;
const isStale = (lastRunAt: string | null | undefined): boolean =>
  !lastRunAt || Date.now() - new Date(lastRunAt).getTime() > DAY_MS;

const healthOf = (sources: Source[]): TierHealth =>
  sources.reduce<TierHealth>(
    (health, s) => {
      switch (s.last_status) {
        case 'ok':
          return { ...health, ok: health.ok + 1 };
        case 'partial':
          return { ...health, partial: health.partial + 1 };
        case 'error':
          return { ...health, error: health.error + 1 };
        default:
          return { ...health, unknown: health.unknown + 1 };
      }
    },
    { ok: 0, partial: 0, error: 0, unknown: 0 },
  );

@Component({
  selector: 'jae-sources',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    ButtonComponent,
    StatTileComponent,
    TagComponent,
    EmptyStateComponent,
    SkeletonComponent,
    SourceRowComponent,
    RunProgressComponent,
    SourceSuggestionsComponent,
  ],
  templateUrl: './sources.component.html',
})
export class SourcesComponent implements OnDestroy {
  private readonly sourcesApi = inject(SourcesService);
  private readonly discoveryApi = inject(DiscoveryService);

  readonly sources = signal<Source[]>([]);
  readonly runs = signal<ImportRun[]>([]);
  readonly loading = signal(true);
  readonly starting = signal(false);
  readonly runProgress = signal<RunProgress | null>(null);

  readonly running = computed(() => this.runProgress()?.status === 'running');

  readonly groupedSources = computed<TierGroup[]>(() => {
    const sources = this.sources();
    return TIER_ORDER.map((tier) => {
      const tierSources = sources.filter((s) => (TIER_BY_TYPE[s.source_type] ?? 'Other') === tier);
      return { tier, sources: tierSources, health: healthOf(tierSources) };
    }).filter((group) => group.sources.length > 0);
  });

  /** Expanded tier keys — collapsed (empty) by default given the source-catalog size. */
  readonly expandedTiers = signal<ReadonlySet<string>>(new Set());

  readonly staleSources = computed(() =>
    this.sources().filter((s) => s.is_active && isStale(s.last_run_at)),
  );

  readonly activeCount = computed(() => this.sources().filter((s) => s.is_active).length);
  readonly totalNew = computed(() => this.sources().reduce((sum, s) => sum + (latestOf(s).added ?? 0), 0));
  readonly totalErrors = computed(() =>
    this.sources().reduce((sum, s) => sum + (latestOf(s).errors ?? 0), 0),
  );

  private pollSub: Subscription | null = null;

  constructor() {
    this.loadSources();
    this.loadRuns();
  }

  ngOnDestroy(): void {
    this.pollSub?.unsubscribe();
  }

  runDiscovery(): void {
    if (this.running() || this.starting()) return;
    this.starting.set(true);
    this.discoveryApi.startDiscoveryRun().subscribe({
      next: (res) => {
        this.starting.set(false);
        this.runProgress.set({ status: 'running', done: 0, total: 0, stage: 'starting' });
        this.pollRun(res.token ?? '');
      },
      error: () => this.starting.set(false),
    });
  }

  isTierExpanded(tier: string): boolean {
    return this.expandedTiers().has(tier);
  }

  toggleTier(tier: string): void {
    const next = new Set(this.expandedTiers());
    if (next.has(tier)) {
      next.delete(tier);
    } else {
      next.add(tier);
    }
    this.expandedTiers.set(next);
  }

  runTotals(run: ImportRun): RunTotals {
    return (run.sources ?? []).reduce<RunTotals>(
      (totals, s) => ({
        fetched: totals.fetched + (s.fetched ?? 0),
        added: totals.added + (s.added ?? 0),
        duplicates: totals.duplicates + (s.duplicates ?? 0),
        errors: totals.errors + (s.errors ?? 0),
      }),
      { fetched: 0, added: 0, duplicates: 0, errors: 0 },
    );
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  private loadSources(): void {
    this.sourcesApi.listSources().subscribe((sources) => {
      this.sources.set(sources);
      this.loading.set(false);
    });
  }

  private loadRuns(): void {
    this.discoveryApi.listDiscoveryRuns().subscribe((runs) => this.runs.set(runs));
  }

  private pollRun(token: string): void {
    this.pollSub?.unsubscribe();
    this.pollSub = timer(0, POLL_MS)
      .pipe(switchMap(() => this.discoveryApi.getDiscoveryRunProgress({ token })))
      .subscribe((progress) => {
        this.runProgress.set(progress);
        if (progress.status === 'done' || progress.status === 'error') {
          this.pollSub?.unsubscribe();
          this.pollSub = null;
          this.loadSources();
          this.loadRuns();
        }
      });
  }
}
