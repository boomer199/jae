import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';

/** Generic "coming in Phase N" page; title/phase/description arrive via route data. */
@Component({
  selector: 'jae-placeholder-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent],
  template: `
    <h1 class="font-serif text-3xl font-semibold">{{ title() }}</h1>
    <jae-empty-state
      class="mt-6 block"
      [title]="title() + ' arrives in ' + phase()"
      [message]="description()"
    />
  `,
})
export class PlaceholderPageComponent {
  readonly title = input.required<string>();
  readonly phase = input.required<string>();
  readonly description = input.required<string>();
}
