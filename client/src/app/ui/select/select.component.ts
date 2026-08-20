/** Light-minimal form primitive — labeled <select> with two-way bound value and optional error state. */

import { ChangeDetectionStrategy, Component, input, model } from '@angular/core';

export interface SelectOption {
  value: string;
  label: string;
}

@Component({
  selector: 'jae-select',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './select.component.html',
})
export class SelectComponent {
  readonly label = input.required<string>();
  readonly options = input<SelectOption[]>([]);
  readonly error = input<string | undefined>(undefined);
  readonly value = model<string>('');
}
