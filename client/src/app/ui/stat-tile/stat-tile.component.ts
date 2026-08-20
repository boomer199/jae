/** Light-minimal metric primitive — small card pairing a mono-font value with a muted label. */

import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-stat-tile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './stat-tile.component.html',
  host: { class: 'block min-w-28 rounded-card border border-line bg-surface px-5 py-4' },
})
export class StatTileComponent {
  readonly value = input.required<string>();
  readonly label = input.required<string>();
  readonly hint = input<string | undefined>(undefined);
}
