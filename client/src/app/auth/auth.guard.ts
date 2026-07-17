/**
 * Route guard protecting authenticated routes — redirects to /login when
 * unauthenticated, or /welcome when setup is incomplete (no role types).
 */
import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthStore } from './auth.service';

export const authGuard: CanActivateFn = async () => {
  const store = inject(AuthStore);
  const router = inject(Router);
  if (!store.accessToken() && !store.refreshToken) return router.parseUrl('/login');
  if (store.setup() === null) {
    try {
      await store.loadMe();
    } catch {
      return router.parseUrl('/login');
    }
  }
  if (store.setup()?.role_type_count === 0) return router.parseUrl('/welcome');
  return true;
};
