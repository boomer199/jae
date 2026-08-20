/** Light-minimal loading placeholder — a pulsing block sized via width/height inputs. */

import { ChangeDetectionStrategy, Component, input } from '@angular/core';

@Component({
  selector: 'jae-skeleton',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './skeleton.component.html',
  host: {
    class: 'block animate-pulse motion-reduce:animate-none rounded-control bg-raised',
    '[style.width]': 'width()',
    '[style.height]': 'height()',
  },
})
export class SkeletonComponent {
  readonly width = input('100%');
  readonly height = input('1rem');
}
