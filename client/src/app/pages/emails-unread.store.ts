/** Root-provided store for the /emails "needs action" count (status new or classified) --
 * backs the sidebar Emails nav badge. Fetches once on construction when authenticated and
 * refreshes on a 60s interval; refresh() is also called by the /emails page after triage. */
import { DestroyRef, Injectable, inject, signal } from '@angular/core';
import { EmailsService } from '../api/services/emails.service';
import { AuthStore } from '../auth/auth.service';

const REFRESH_INTERVAL_MS = 60_000;

@Injectable({ providedIn: 'root' })
export class EmailsUnreadStore {
  private readonly api = inject(EmailsService);
  private readonly auth = inject(AuthStore);

  readonly count = signal(0);
  readonly urgent = signal(0);

  constructor() {
    if (this.isAuthenticated()) this.refresh();

    const timer = setInterval(() => {
      if (this.isAuthenticated()) this.refresh();
    }, REFRESH_INTERVAL_MS);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  private isAuthenticated(): boolean {
    return !!this.auth.accessToken() || !!this.auth.refreshToken;
  }

  /** Re-fetches the count; safe to call eagerly (e.g. after a triage action) since callers
   * that can reach an authed page always have a token by then. Best-effort on failure -- it
   * just leaves the last known count on screen rather than surfacing an error. */
  refresh(): void {
    this.api.getEmailsUnreadCount().subscribe({
      next: (result) => {
        this.count.set(result.count ?? 0);
        this.urgent.set(result.urgent ?? 0);
      },
      error: () => undefined,
    });
  }
}
