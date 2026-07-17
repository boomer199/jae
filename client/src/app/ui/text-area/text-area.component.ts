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
