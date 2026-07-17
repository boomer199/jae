import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';

/** Generic "coming in Phase N" page; title/phase/description arrive via route data. */
@Component({
  selector: 'jae-placeholder-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent],
  templateUrl: './placeholder-page.component.html',
})
export class PlaceholderPageComponent {
  readonly title = input.required<string>();
  readonly phase = input.required<string>();
  readonly description = input.required<string>();
}
