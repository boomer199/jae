/** Ink & Iris insights stat tile — a big number with a label and optional sub-hint. */
import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-stat-tile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './stat-tile.component.html',
})
export class StatTileComponent {
  readonly label = input.required<string>();
  readonly value = input.required<string>();
  readonly hint = input<string | undefined>(undefined);
}
