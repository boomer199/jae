/** Light-minimal form primitive — labeled single-line input with two-way bound value and optional error. */

import { ChangeDetectionStrategy, Component, input, model } from '@angular/core';

@Component({
  selector: 'jae-text-field',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './text-field.component.html',
})
export class TextFieldComponent {
  readonly label = input.required<string>();
  readonly type = input('text');
  readonly error = input<string | undefined>(undefined);
  readonly value = model<string>('');
}
