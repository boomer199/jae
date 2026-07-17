/** Ink & Iris label primitive — small neutral or accent-toned tag, never pill-shaped per the design rules. */

import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export type TagTone = 'neutral' | 'accent';

const BASE = 'inline-flex items-center rounded-control px-2.5 py-0.5 text-xs font-medium';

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
  protected readonly classes = computed(() => `${BASE} ${TONES[this.tone()]}`);
}
