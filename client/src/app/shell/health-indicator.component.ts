/** Shell footer widget — shows the app version with a live status dot (green when the API/DB
 * is reachable, red when it's offline), polled from the backend health endpoint. */

import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';
import { HealthService } from '../api/services/health.service';
import { APP_VERSION } from '../version';

@Component({
  selector: 'jae-health-indicator',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './health-indicator.component.html',
  host: { class: 'flex items-center gap-2' },
})
export class HealthIndicatorComponent {
  private readonly api = inject(HealthService);
  readonly version = APP_VERSION;
  readonly health = toSignal(this.api.getHealth().pipe(catchError(() => of(null))), {
    initialValue: null,
  });
}
