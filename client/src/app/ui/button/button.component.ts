/** Light-minimal button primitive — applies primary/ghost/danger variant styling to native <button jae-button>. */

import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export type ButtonVariant = 'primary' | 'ghost' | 'danger';

const BASE =
  'inline-flex items-center gap-2 rounded-control px-4 py-2 text-sm font-medium ' +
  'transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-accent ' +
  'focus-visible:outline-offset-2 disabled:opacity-50 disabled:pointer-events-none';

const VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-on-accent hover:bg-accent-hover',
  ghost: 'bg-surface text-ink border border-line hover:bg-raised',
  danger: 'bg-danger text-on-accent hover:bg-danger/90',
};

@Component({
  selector: 'button[jae-button]',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './button.component.html',
  host: { '[class]': 'classes()' },
})
export class ButtonComponent {
  readonly variant = input<ButtonVariant>('primary');
  protected readonly classes = computed(() => `${BASE} ${VARIANTS[this.variant()]}`);
}
