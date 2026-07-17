import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-empty-state',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 class="font-serif text-xl font-semibold">{{ title() }}</h2>
    <p class="mt-1 max-w-prose text-sm text-muted">{{ message() }}</p>
    <div class="mt-4"><ng-content /></div>
  `,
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
