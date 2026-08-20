/** canMatch guard for the public homepage — matches the '' route only for logged-out visitors,
 * so authenticated users fall through to the guarded shell (which lands them on the dashboard). */
import { inject } from '@angular/core';
import { CanMatchFn } from '@angular/router';
import { AuthStore } from './auth.service';

export const publicHomeGuard: CanMatchFn = () => {
  const store = inject(AuthStore);
  return !store.accessToken() && !store.refreshToken;
};
