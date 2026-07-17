import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { HealthIndicatorComponent } from './health-indicator.component';
import { NAV_GROUPS } from './nav';

@Component({
  selector: 'jae-shell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, HealthIndicatorComponent],
  templateUrl: './shell.component.html',
})
export class ShellComponent {
  protected readonly groups = NAV_GROUPS;
}
