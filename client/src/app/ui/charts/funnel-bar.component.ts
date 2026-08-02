/** Insights funnel bars — each pipeline step as a proportional bar with count + conversion. */
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export interface FunnelStep {
  name: string;
  count: number;
  pct: number | null;
}

@Component({
  selector: 'jae-funnel-bar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './funnel-bar.component.html',
})
export class FunnelBarComponent {
  readonly steps = input.required<FunnelStep[]>();
  protected readonly rows = computed(() => {
    const max = Math.max(1, ...this.steps().map((s) => s.count));
    return this.steps().map((s) => ({ ...s, widthPct: Math.round((s.count / max) * 100) }));
  });
}
