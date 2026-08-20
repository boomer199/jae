/** Light-minimal surface primitive — a bordered, rounded card container for projected content. */

import { ChangeDetectionStrategy, Component } from '@angular/core';

@Component({
  selector: 'jae-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './card.component.html',
  host: { class: 'block rounded-card border border-line bg-surface' },
})
export class CardComponent {}
