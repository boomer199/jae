import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-empty-state',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './empty-state.component.html',
  host: {
    class:
      'flex flex-col items-center justify-center rounded-card border border-dashed ' +
      'border-line px-8 py-16 text-center',
  },
})
export class EmptyStateComponent {
  readonly title = input.required<string>();
  readonly message = input.required<string>();
}
