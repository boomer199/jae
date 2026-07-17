import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, of } from 'rxjs';
import { HealthService } from '../api/services/health.service';

@Component({
  selector: 'jae-health-indicator',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (health(); as h) {
      <span
        class="inline-block size-2 rounded-full"
        [class.bg-ok]="h.db_ok"
        [class.bg-warn]="!h.db_ok"
      ></span>
      <span>API <span class="font-mono text-ink">{{ h.version }}</span></span>
    } @else {
      <span class="inline-block size-2 rounded-full bg-danger"></span>
      <span>API offline</span>
    }
  `,
  host: { class: 'flex items-center gap-2' },
})
export class HealthIndicatorComponent {
  private readonly api = inject(HealthService);
  readonly health = toSignal(this.api.getHealth().pipe(catchError(() => of(null))), {
    initialValue: null,
  });
}
