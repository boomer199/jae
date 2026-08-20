/** Light-minimal label primitive — small neutral or accent-toned tag, never pill-shaped per the design
 * rules. Optionally `removable`: the chip grows on hover/focus to reveal an in-chip "×" button
 * (a width/padding transition, never a shape change), instead of a separate external button. */

import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

export type TagTone = 'neutral' | 'accent';

const BASE = 'group inline-flex items-center rounded-control px-2.5 py-0.5 text-xs font-medium';

const TONES: Record<TagTone, string> = {
  neutral: 'bg-raised text-muted border border-line',
  accent: 'bg-accent-soft text-accent-text',
};

@Component({
  selector: 'jae-tag',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './tag.component.html',
  host: { '[class]': 'classes()' },
})
export class TagComponent {
  readonly tone = input<TagTone>('neutral');
  /** When true, renders a collapsed in-chip "×" button that expands open on chip hover/focus. */
  readonly removable = input<boolean>(false);
  /** Accessible label for the remove button; callers should include the tag's own name. */
  readonly removeLabel = input<string>('Remove tag');
  readonly remove = output<void>();

  protected readonly classes = computed(() => `${BASE} ${TONES[this.tone()]}`);

  protected onRemove(event: Event): void {
    event.stopPropagation();
    this.remove.emit();
  }
}
