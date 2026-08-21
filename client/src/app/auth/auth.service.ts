/**
 * AuthStore — signal-based auth state: holds the access token in memory and
 * the refresh token in localStorage; login/register/refresh/loadMe/logout.
 */
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { AuthService as AuthApi } from '../api/services/auth.service';
import { AdminService } from '../api/services/admin.service';
import { FavoritesStoreService } from '../pages/favorites-store.service';

const REFRESH_KEY = 'jae_refresh';
// Holds {adminRefresh, targetEmail} while an admin is impersonating a user, so the session can be
// restored on exit and the banner survives a page reload.
const IMPERSONATION_KEY = 'jae_impersonation';

export interface Setup {
  has_api_key: boolean;
  role_type_count: number;
  is_admin?: boolean;
}

@Injectable({ providedIn: 'root' })
export class AuthStore {
  private readonly api = inject(AuthApi);
  private readonly admin = inject(AdminService);
  // Per-user cache that must be dropped whenever the acting identity changes (see reset() calls).
  private readonly favorites = inject(FavoritesStoreService);
  readonly accessToken = signal<string | null>(null);
  readonly setup = signal<Setup | null>(null);
  /** True once loadMe() sees an admin caller; drives the shell's Admin nav link. */
  readonly isAdmin = computed(() => this.setup()?.is_admin === true);
  // Exposed so the UI can nudge unverified users; login is never hard-blocked on it.
  readonly emailVerified = signal<boolean | null>(null);
  /** The impersonated user's email while an admin is "viewing as" them (drives the exit banner);
   * seeded from localStorage so it survives a reload. */
  readonly impersonating = signal<string | null>(
    (JSON.parse(localStorage.getItem(IMPERSONATION_KEY) ?? 'null') as {
      targetEmail?: string;
    } | null)?.targetEmail ?? null,
  );

  get refreshToken(): string | null {
    return localStorage.getItem(REFRESH_KEY);
  }

  private store(access: string, refresh: string): void {
    this.accessToken.set(access);
    localStorage.setItem(REFRESH_KEY, refresh);
  }

  async login(email: string, password: string): Promise<void> {
    const r = await firstValueFrom(this.api.login({ body: { email, password } }));
    this.store(r.access!, r.refresh!);
    await this.loadMe();
  }

  async register(email: string, password: string, displayName: string): Promise<void> {
    const r = await firstValueFrom(
      this.api.register({ body: { email, password, display_name: displayName } }),
    );
    this.store(r.access!, r.refresh!);
    await this.loadMe();
  }

  async refresh(): Promise<boolean> {
    if (!this.refreshToken) return false;
    try {
      const r = await firstValueFrom(this.api.refresh());
      this.accessToken.set(r.access!);
      return true;
    } catch {
      this.logout();
      return false;
    }
  }

  async loadMe(): Promise<void> {
    const me = await firstValueFrom(this.api.getMe());
    this.setup.set(me.setup as Setup);
    this.emailVerified.set(me.user?.email_verified ?? null);
  }

  /** Finish a Google sign-in: the callback page hands us the JWTs from the URL fragment. */
  async completeOAuth(access: string, refresh: string): Promise<void> {
    this.store(access, refresh);
    await this.loadMe();
  }

  async requestPasswordReset(email: string): Promise<void> {
    await firstValueFrom(this.api.passwordResetRequest({ body: { email } }));
  }

  async confirmPasswordReset(token: string, newPassword: string): Promise<void> {
    await firstValueFrom(
      this.api.passwordResetConfirm({ body: { token, new_password: newPassword } }),
    );
  }

  async verifyEmail(token: string): Promise<boolean> {
    const r = await firstValueFrom(this.api.verifyEmail({ token }));
    const verified = r.email_verified ?? false;
    this.emailVerified.set(verified);
    return verified;
  }

  /** Admin "view as": stash the admin's refresh token, swap in the target user's fresh JWTs, and
   * reload the session as them. The exit banner reads `impersonating`. */
  async impersonate(userId: number, targetEmail: string): Promise<void> {
    const adminRefresh = this.refreshToken;
    const r = await firstValueFrom(this.admin.adminImpersonateUser({ user_id: userId }));
    localStorage.setItem(IMPERSONATION_KEY, JSON.stringify({ adminRefresh, targetEmail }));
    this.store(r.access!, r.refresh!);
    this.favorites.reset(); // drop the admin's cached favorites so the page refetches as the target
    await this.loadMe();
    this.impersonating.set(targetEmail);
  }

  /** End impersonation: restore the admin's session from the stashed refresh token. */
  async exitImpersonation(): Promise<void> {
    const raw = localStorage.getItem(IMPERSONATION_KEY);
    localStorage.removeItem(IMPERSONATION_KEY);
    this.impersonating.set(null);
    const adminRefresh = raw ? ((JSON.parse(raw).adminRefresh as string | null) ?? null) : null;
    if (adminRefresh) {
      localStorage.setItem(REFRESH_KEY, adminRefresh);
      this.favorites.reset(); // drop the target's cached favorites so we refetch as the admin
      await this.refresh();
      await this.loadMe();
    } else {
      this.logout();
    }
  }

  logout(): void {
    this.accessToken.set(null);
    this.setup.set(null);
    this.emailVerified.set(null);
    this.impersonating.set(null);
    this.favorites.reset(); // never carry one user's favorites into the next login
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(IMPERSONATION_KEY);
  }
}
