/** Ink & Iris icon-button primitive — a star toggle (filled when favorited) for a company, with
 * an accessible "(Un)favorite {company}" label and click-stopPropagation baked in. */

import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

@Component({
  selector: 'button[jae-star-button]',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './star-button.component.html',
  host: {
    type: 'button',
    '[class]': 'classes()',
    '[attr.aria-label]': 'ariaLabel()',
    '[attr.aria-pressed]': 'filled()',
    '(click)': 'onClick($event)',
  },
})
export class StarButtonComponent {
  readonly filled = input<boolean>(false);
  readonly company = input.required<string>();

  readonly toggled = output<void>();

  protected readonly ariaLabel = computed(() => `${this.filled() ? 'Unfavorite' : 'Favorite'} ${this.company()}`);
  protected readonly classes = computed(
    () =>
      `inline-flex h-8 w-8 flex-none items-center justify-center rounded-control transition-colors ` +
      `duration-150 hover:bg-raised focus-visible:outline-2 focus-visible:outline-accent-text ` +
      `focus-visible:outline-offset-2 ${this.filled() ? 'text-warn' : 'text-muted'}`,
  );

  protected onClick(event: Event): void {
    event.stopPropagation();
    this.toggled.emit();
  }
}
