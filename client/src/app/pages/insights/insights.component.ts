/** Insights page — the read-only analytics dashboard: fetches GET /api/insights for a selected
 * range and renders the six sections via the ui/charts primitives, each with an empty state. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { InsightsService } from '../../api/services/insights.service';
import { Insights } from '../../api/models/insights';
import { CardComponent } from '../../ui/card/card.component';
import { ButtonComponent } from '../../ui/button/button.component';
import { StatTileComponent } from '../../ui/stat-tile/stat-tile.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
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

function pct(value: number | null | undefined): string {
  return value == null ? '—' : `${Math.round(value * 100)}%`;
}

function usd(value: number | undefined): string {
  return `$${(value ?? 0).toFixed(2)}`;
}

@Component({
  selector: 'jae-insights',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    CardComponent,
    ButtonComponent,
    StatTileComponent,
    SkeletonComponent,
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

  readonly scoring = computed(() => this.data()?.scoring ?? null);

  readonly scoreBars = computed<Bar[]>(() =>
    (this.scoring()?.ai_distribution ?? []).map((b) => ({ label: b.bucket, value: b.count })),
  );

  /** Interview/response rate by AI-score bucket — the "do higher scores convert?" payoff. */
  readonly calibration = computed(() => this.scoring()?.calibration ?? []);
  readonly calibrationEmpty = computed(() => this.calibration().every((b) => b.applications === 0));

  readonly sources = computed(() => this.data()?.sources ?? []);

  readonly companies = computed(() => this.data()?.companies ?? null);
  readonly topCompanies = computed(() => this.companies()?.top ?? []);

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

  /** Weekly spend per source — the spend-over-time trend, alongside the by-source total bars. */
  readonly spendSeries = computed<{ weeks: string[]; series: Series[] }>(() => {
    const s = this.spend();
    const bySourceSeries = (s?.by_source_series ?? {}) as Record<string, number[]>;
    return {
      weeks: s?.weeks ?? [],
      series: Object.entries(bySourceSeries).map(([name, values]) => ({ name, values })),
    };
  });

  usd(value: number | undefined): string {
    return usd(value);
  }

  pct(value: number | null | undefined): string {
    return pct(value);
  }
}
