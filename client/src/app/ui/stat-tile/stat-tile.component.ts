import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-stat-tile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="font-mono text-2xl font-semibold tabular-nums">{{ value() }}</div>
    <div class="text-xs font-medium text-muted">{{ label() }}</div>
  `,
  host: { class: 'block min-w-28 rounded-card border border-line bg-surface px-4 py-3' },
})
export class StatTileComponent {
  readonly value = input.required<string>();
  readonly label = input.required<string>();
}
