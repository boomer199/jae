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
