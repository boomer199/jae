/** Insights multi-series line chart — inline SVG over weekly buckets, dependency-free. */
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export interface Series {
  name: string;
  values: number[];
}

@Component({
  selector: 'jae-line-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './line-chart.component.html',
  styles: `
    .series-0 {
      stroke: var(--color-accent);
    }
    .series-0-dot {
      background: var(--color-accent);
    }
    .series-1 {
      stroke: var(--color-ok);
    }
    .series-1-dot {
      background: var(--color-ok);
    }
    .series-2 {
      stroke: var(--color-warn);
    }
    .series-2-dot {
      background: var(--color-warn);
    }
    .series-3 {
      stroke: var(--color-danger);
    }
    .series-3-dot {
      background: var(--color-danger);
    }
    .series-4 {
      stroke: var(--color-accent-hover);
    }
    .series-4-dot {
      background: var(--color-accent-hover);
    }
    .series-5 {
      stroke: var(--color-muted);
    }
    .series-5-dot {
      background: var(--color-muted);
    }
  `,
})
export class LineChartComponent {
  readonly weeks = input.required<string[]>();
  readonly series = input.required<Series[]>();
  protected readonly W = 100;
  protected readonly H = 40;
  protected readonly lines = computed(() => {
    const weeks = this.weeks();
    if (weeks.length === 0) return [];
    const max = Math.max(1, ...this.series().flatMap((s) => s.values));
    const stepX = weeks.length > 1 ? this.W / (weeks.length - 1) : 0;
    return this.series().map((s, i) => ({
      name: s.name,
      klass: `series-${i % 6}`,
      points: s.values
        .map((v, x) => `${(x * stepX).toFixed(1)},${(this.H - (v / max) * this.H).toFixed(1)}`)
        .join(' '),
    }));
  });
}
