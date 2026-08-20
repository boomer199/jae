/** Insights page — the read-only analytics dashboard: fetches GET /api/insights for a selected
 * range and renders the six sections via the ui/charts primitives, each with an empty state. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { InsightsService } from '../../api/services/insights.service';
import { Insights } from '../../api/models/insights';
import { CardComponent } from '../../ui/card/card.component';
import { ButtonComponent } from '../../ui/button/button.component';
import { StatTileComponent } from '../../ui/stat-tile/stat-tile.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { FunnelBarComponent, FunnelStep } from '../../ui/charts/funnel-bar.component';
import { BarChartComponent, Bar } from '../../ui/charts/bar-chart.component';
import { LineChartComponent, Series } from '../../ui/charts/line-chart.component';

type Range = '30d' | '90d' | '12mo' | 'all';
const RANGES: { key: Range; label: string }[] = [
  { key: '30d', label: '30d' },
  { key: '90d', label: '90d' },
  { key: '12mo', label: '12mo' },
  { key: 'all', label: 'All' },
];

const LOAD_ERROR_MESSAGE = "Couldn't load your insights.";

/** Local shapes for the `Raw`/`any` nested fields the generated Insights model leaves untyped
 * (marshmallow declares them as `fields.Raw()` since the backend TypedDicts don't surface in the
 * OpenAPI schema) — kept in sync with src/jae/insights/service.py's dict shapes by hand. */
interface Velocity {
  median_days_to_first_response?: number | null;
  median_days_to_interview?: number | null;
}
interface StuckRow {
  application_id: number;
  company: string;
  title: string;
  stage_name: string;
  days_in_stage: number;
}
interface DiscoveryFunnel {
  discovered: number;
  scored: number;
  tracked: number;
}
interface HistBucket {
  bucket: string;
  count: number;
}
interface ByRoleRow {
  role: string;
  applied: number;
  interview: number;
  offer: number;
}
interface Efficiency {
  cost_per_job_scored?: number | null;
  cost_per_application?: number | null;
  cost_per_material?: number | null;
}
interface MaterialsSummary {
  by_kind?: { kind: string; count: number }[];
  edited_rate?: number | null;
}
interface ByModelRow {
  model: string;
  usd: number;
}

function pct(value: number | null | undefined): string {
  return value == null ? '—' : `${Math.round(value * 100)}%`;
}

function usd(value: number | undefined): string {
  return `$${(value ?? 0).toFixed(2)}`;
}

function usdOrDash(value: number | null | undefined): string {
  return value == null ? '—' : usd(value);
}

@Component({
  selector: 'jae-insights',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    CardComponent,
    ButtonComponent,
    StatTileComponent,
    SkeletonComponent,
    EmptyStateComponent,
    FunnelBarComponent,
    BarChartComponent,
    LineChartComponent,
  ],
  templateUrl: './insights.component.html',
})
export class InsightsComponent {
  private readonly api = inject(InsightsService);

  readonly ranges = RANGES;
  /** Placeholder count for the KPI-tile skeleton row while the first fetch is in flight. */
  protected readonly kpiPlaceholders = [0, 1, 2, 3];

  readonly range = signal<Range>('90d');
  readonly loading = signal(true);
  readonly loadError = signal<string | null>(null);
  readonly data = signal<Insights | null>(null);

  constructor() {
    this.load();
  }

  setRange(range: Range): void {
    if (range === this.range()) return;
    this.range.set(range);
    this.load();
  }

  /** Re-runs the fetch for the current range — wired to the error state's Retry action. */
  reload(): void {
    this.load();
  }

  private load(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.api.getInsights({ range: this.range() }).subscribe({
      next: (d) => {
        this.data.set(d);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.loadError.set(LOAD_ERROR_MESSAGE);
      },
    });
  }

  readonly kpis = computed(() => {
    const d = this.data();
    if (!d) return [];
    const o = d.funnel?.outcomes;
    return [
      { label: 'Tracked', value: String(d.funnel?.total_applications ?? 0) },
      { label: 'Response rate', value: pct(o?.response_rate) },
      { label: 'Interview rate', value: pct(o?.interview_rate) },
      { label: 'Offer rate', value: pct(o?.offer_rate) },
    ];
  });

  readonly funnelSteps = computed<FunnelStep[]>(() =>
    (this.data()?.funnel?.stages ?? []).map((s) => ({
      name: s.name ?? '',
      count: s.reached_count ?? 0,
      pct: s.conversion_from_prev_pct ?? null,
    })),
  );

  /** funnel.stages/stuck are always present (≥1 configured stage) even for a brand-new user, so
   * length checks are never a valid empty signal — key off the real denominator instead. */
  readonly funnelEmpty = computed(() => (this.data()?.funnel?.total_applications ?? 0) === 0);

  readonly velocity = computed<Velocity>(() => (this.data()?.funnel?.velocity ?? {}) as Velocity);

  readonly stuck = computed<StuckRow[]>(() => (this.data()?.funnel?.stuck ?? []) as StuckRow[]);

  readonly activitySeries = computed<{ weeks: string[]; series: Series[] }>(() => {
    const a = this.data()?.activity;
    if (!a) return { weeks: [], series: [] };
    return {
      weeks: a.weeks ?? [],
      series: [
        { name: 'Discovered', values: a.discovered ?? [] },
        { name: 'Tracked', values: a.tracked ?? [] },
        { name: 'Advanced', values: a.advanced ?? [] },
        { name: 'Responses', values: a.responses ?? [] },
      ],
    };
  });

  /** activity.weeks always has ≥1 week (the range's own span, even with zero rows in it), so an
   * empty-weeks check never fires for a new user — key off every bucketed value being zero. */
  readonly activityEmpty = computed(() =>
    this.activitySeries().series.every((s) => s.values.every((v) => v === 0)),
  );

  readonly scoring = computed(() => this.data()?.scoring ?? null);

  readonly scoreBars = computed<Bar[]>(() =>
    (this.scoring()?.ai_distribution ?? []).map((b) => ({ label: b.bucket, value: b.count })),
  );

  readonly detBars = computed<Bar[]>(() =>
    (this.scoring()?.deterministic_distribution ?? []).map((b: HistBucket) => ({
      label: b.bucket,
      value: b.count,
    })),
  );

  /** scoring.ai_distribution always carries 10 fixed buckets (all zero-count for a new user), so
   * the real empty signal is whether anything has been AI-scored at all. */
  readonly scoringEmpty = computed(() => (this.data()?.scoring?.scored_count ?? 0) === 0);

  readonly discoveryFunnel = computed<DiscoveryFunnel>(
    () => (this.scoring()?.discovery_funnel ?? { discovered: 0, scored: 0, tracked: 0 }) as DiscoveryFunnel,
  );

  readonly discoveryFunnelSteps = computed<FunnelStep[]>(() => {
    const d = this.discoveryFunnel();
    return [
      { name: 'Discovered', count: d.discovered, pct: null },
      { name: 'Scored', count: d.scored, pct: d.discovered > 0 ? d.scored / d.discovered : null },
      { name: 'Tracked', count: d.tracked, pct: d.scored > 0 ? d.tracked / d.scored : null },
    ];
  });

  /** Interview/response rate by AI-score bucket — the "do higher scores convert?" payoff. */
  readonly calibration = computed(() => this.scoring()?.calibration ?? []);
  readonly calibrationEmpty = computed(() => this.calibration().every((b) => b.applications === 0));

  readonly sources = computed(() => this.data()?.sources ?? []);

  readonly companies = computed(() => this.data()?.companies ?? null);
  readonly topCompanies = computed(() => this.companies()?.top ?? []);
  readonly byRole = computed<ByRoleRow[]>(() => (this.companies()?.by_role ?? []) as ByRoleRow[]);

  readonly spend = computed(() => this.data()?.spend ?? null);

  readonly spendBars = computed<Bar[]>(() =>
    (this.spend()?.by_source ?? []).map((r) => ({ label: r.source, value: Math.round(r.usd * 100) / 100 })),
  );

  readonly spendPct = computed(() => {
    const s = this.spend();
    const budget = s?.budget_usd ?? 0;
    if (budget <= 0) return 0;
    return Math.min(100, Math.round(((s?.mtd_usd ?? 0) / budget) * 100));
  });

  /** Weekly spend per source — the spend-over-time trend, alongside the by-source total bars.
   * by_source_series always carries every default spend source (even ones never used), so flat
   * all-zero series are filtered out here rather than rendered as noise. */
  readonly spendSeries = computed<{ weeks: string[]; series: Series[] }>(() => {
    const s = this.spend();
    const bySourceSeries = (s?.by_source_series ?? {}) as Record<string, number[]>;
    return {
      weeks: s?.weeks ?? [],
      series: Object.entries(bySourceSeries)
        .map(([name, values]) => ({ name, values }))
        .filter((series) => series.values.some((v) => v !== 0)),
    };
  });

  /** spend.weeks always has ≥1 week, so key the trend's empty state off actual nonzero spend. */
  readonly spendEmpty = computed(() =>
    this.spendSeries().series.every((s) => s.values.every((v) => v === 0)),
  );

  readonly efficiency = computed<Efficiency>(() => (this.spend()?.efficiency ?? {}) as Efficiency);

  readonly materials = computed<MaterialsSummary>(() => (this.spend()?.materials ?? {}) as MaterialsSummary);
  readonly materialsByKind = computed(() => this.materials().by_kind ?? []);

  readonly byModel = computed<ByModelRow[]>(() => (this.spend()?.by_model ?? []) as ByModelRow[]);

  usd(value: number | undefined): string {
    return usd(value);
  }

  usdOrDash(value: number | null | undefined): string {
    return usdOrDash(value);
  }

  pct(value: number | null | undefined): string {
    return pct(value);
  }
}
