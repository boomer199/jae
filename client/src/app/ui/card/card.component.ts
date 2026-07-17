import { ChangeDetectionStrategy, Component } from '@angular/core';

@Component({
  selector: 'jae-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-content />`,
  host: { class: 'block rounded-card border border-line bg-surface' },
})
export class CardComponent {}
