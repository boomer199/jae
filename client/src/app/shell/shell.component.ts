/**
 * Application shell — sidebar nav (from NAV_GROUPS) + router outlet + health
 * indicator, wrapping every authenticated JAE page.
 */

import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { HealthIndicatorComponent } from './health-indicator.component';
import { NAV_GROUPS, NavItem } from './nav';
import { EmailsUnreadStore } from '../pages/emails-unread.store';
import { TourComponent } from '../pages/tour.component';
import { AuthStore } from '../auth/auth.service';
import { AuthService as AuthApi } from '../api/services/auth.service';

@Component({
  selector: 'jae-shell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, HealthIndicatorComponent, TourComponent],
  templateUrl: './shell.component.html',
})
export class ShellComponent {
  private readonly emailsUnread = inject(EmailsUnreadStore);
  private readonly auth = inject(AuthStore);
  private readonly authApi = inject(AuthApi);
  private readonly router = inject(Router);

  protected readonly groups = NAV_GROUPS;
  /** Gates the owner-only Admin nav link; set from GET /api/auth/me's setup.is_admin. */
  protected readonly isAdmin = this.auth.isAdmin;
  /** Non-null (target email) while an admin is impersonating a user — drives the exit banner. */
  protected readonly impersonating = this.auth.impersonating;
  /** null while loading, false for an unverified address (drives the non-blocking nudge banner). */
  protected readonly emailVerified = this.auth.emailVerified;
  protected readonly resendingVerification = signal(false);
  protected readonly verificationResent = signal(false);

  /** Re-send the verification email for the signed-in user. Never blocks anything — it's a nudge. */
  protected resendVerification(): void {
    if (this.resendingVerification()) return;
    this.resendingVerification.set(true);
    this.authApi.resendVerification().subscribe({
      next: () => {
        this.verificationResent.set(true);
        this.resendingVerification.set(false);
      },
      error: () => this.resendingVerification.set(false),
    });
  }

  /** Clear the session and return to the public homepage. */
  protected logout(): void {
    this.auth.logout();
    void this.router.navigateByUrl('/');
  }

  /** End "view as" and return to the admin console as yourself. */
  protected async exitImpersonation(): Promise<void> {
    await this.auth.exitImpersonation();
    void this.router.navigateByUrl('/admin');
  }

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
