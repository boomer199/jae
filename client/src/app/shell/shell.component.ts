/**
 * Application shell — sidebar nav (from NAV_GROUPS) + router outlet + health
 * indicator, wrapping every authenticated JAE page.
 */

import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { HealthIndicatorComponent } from './health-indicator.component';
import { NAV_GROUPS, NavItem } from './nav';
import { EmailsUnreadStore } from '../pages/emails-unread.store';
import { TourComponent } from '../pages/tour.component';

@Component({
  selector: 'jae-shell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, HealthIndicatorComponent, TourComponent],
  templateUrl: './shell.component.html',
})
export class ShellComponent {
  private readonly emailsUnread = inject(EmailsUnreadStore);

  protected readonly groups = NAV_GROUPS;

  /** Resolves a nav item's `badge` key to its live count; 0 for items with no badge hook. */
  protected badgeCount(item: NavItem): number {
    switch (item.badge) {
      case 'emails-unread':
        return this.emailsUnread.count();
      default:
        return 0;
    }
  }

  /** Resolves a nav item's live "urgent" (action-needed) count; 0 for items with no badge. */
  protected badgeUrgent(item: NavItem): number {
    switch (item.badge) {
      case 'emails-unread':
        return this.emailsUnread.urgent();
      default:
        return 0;
    }
  }
}
