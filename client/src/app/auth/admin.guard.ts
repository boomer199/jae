/** Route guard for /admin — allows admins through using the already-loaded /me setup flag, and
 * redirects everyone else to /dashboard. Using the cached `isAdmin` state (rather than a fresh
 * API probe on every navigation) means a transient error — e.g. a 401 mid token-refresh — can't
 * bounce a real admin off the console. */
import { inject } from '@angular/core';
import { CanActivateFn, Router, UrlTree } from '@angular/router';
import { AuthStore } from './auth.service';

export const adminGuard: CanActivateFn = async (): Promise<boolean | UrlTree> => {
  const auth = inject(AuthStore);
  const router = inject(Router);
  // On a hard navigation straight to /admin the session may not be loaded yet — load it once.
  if (auth.setup() === null) {
    try {
      await auth.loadMe();
    } catch {
      /* fall through to the isAdmin check, which will be false and redirect */
    }
  }
  return auth.isAdmin() ? true : router.parseUrl('/dashboard');
};
