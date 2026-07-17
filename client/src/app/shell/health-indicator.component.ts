/** Shell footer widget — polls the backend health endpoint and renders API version/DB status. */

import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';
import { HealthService } from '../api/services/health.service';

@Component({
  selector: 'jae-health-indicator',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './health-indicator.component.html',
  host: { class: 'flex items-center gap-2' },
})
export class HealthIndicatorComponent {
  private readonly api = inject(HealthService);
  readonly health = toSignal(this.api.getHealth().pipe(catchError(() => of(null))), {
    initialValue: null,
  });
}
