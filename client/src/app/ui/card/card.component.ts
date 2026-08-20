/** Quiet surface primitive — a borderless white panel that lifts off the soft page
 * ground by tone alone (whitespace/hairlines over boxes) for projected content. */

import { ChangeDetectionStrategy, Component } from '@angular/core';

@Component({
  selector: 'jae-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './card.component.html',
  host: { class: 'block rounded-card bg-surface' },
})
export class CardComponent {}
