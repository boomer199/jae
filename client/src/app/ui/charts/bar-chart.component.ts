/** Insights horizontal bar chart — inline SVG, one bar per datum, dependency-free. */
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export interface Bar {
  label: string;
  value: number;
}

@Component({
  selector: 'jae-bar-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './bar-chart.component.html',
})
export class BarChartComponent {
  readonly bars = input.required<Bar[]>();
  readonly max = input<number | undefined>(undefined);
  protected readonly rows = computed(() => {
    const cap = this.max() ?? Math.max(1, ...this.bars().map((b) => b.value));
    return this.bars().map((b) => ({ ...b, widthPct: Math.round((b.value / cap) * 100) }));
  });
}
