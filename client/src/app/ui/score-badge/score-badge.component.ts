/** Light-minimal score badge — color-banded (no pill; rounded-control) indicator for a 0-100
 * deterministic/AI score; renders a muted dash when unscored. Reused by inbox rows + job detail. */
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

const BASE = 'inline-flex items-center justify-center rounded-control px-2 py-0.5 text-xs font-semibold tabular-nums';
const UNSCORED = 'bg-raised text-muted border border-line';

function bandClasses(score: number): string {
  if (score >= 75) return 'bg-ok/15 text-ok';
  if (score >= 50) return 'bg-accent-soft text-accent-text';
  if (score >= 25) return 'bg-warn/15 text-warn';
  return 'bg-danger/15 text-danger';
}

@Component({
  selector: 'jae-score-badge',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './score-badge.component.html',
  host: { '[class]': 'classes()' },
})
export class ScoreBadgeComponent {
  readonly score = input<number | null | undefined>(undefined);
  readonly label = input('');

  protected readonly classes = computed(() => {
    const s = this.score();
    return `${BASE} ${s == null ? UNSCORED : bandClasses(s)}`;
  });

  protected readonly display = computed(() => {
    const s = this.score();
    return s == null ? '—' : `${s}`;
  });

  protected readonly a11yLabel = computed(() => (this.label() ? `${this.label()}: ${this.display()}` : null));
}
