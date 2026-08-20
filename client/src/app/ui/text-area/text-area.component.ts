/** Light-minimal form primitive — labeled multi-line textarea with two-way bound value and optional error. */

import { ChangeDetectionStrategy, Component, input, model } from '@angular/core';

@Component({
  selector: 'jae-text-area',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './text-area.component.html',
})
export class TextAreaComponent {
  readonly label = input.required<string>();
  readonly rows = input(4);
  readonly error = input<string | undefined>(undefined);
  readonly value = model<string>('');
}
