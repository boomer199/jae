import { HttpInterceptorFn, HttpErrorResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { AuthStore } from './auth.service';

export const jwtInterceptor: HttpInterceptorFn = (req, next) => {
  const store = inject(AuthStore);

  const bearer = (token: string) => req.clone({ setHeaders: { Authorization: `Bearer ${token}` } });

  let authed = req;
  if (req.url.includes('/api/auth/refresh')) {
    const token = store.refreshToken;
    if (token) authed = bearer(token);
  } else if (req.url.includes('/api/') && !req.url.includes('/api/auth/login') && !req.url.includes('/api/auth/register')) {
    const token = store.accessToken();
    if (token) authed = bearer(token);
  }

  return next(authed).pipe(
    catchError((err: HttpErrorResponse) => {
      if (err.status === 401 && store.refreshToken && !req.url.includes('/api/auth/')) {
        return from(store.refresh()).pipe(
          switchMap((ok) => {
            if (!ok) return throwError(() => err);
            const retried = bearer(store.accessToken()!);
            return next(retried);
          }),
        );
      }
      return throwError(() => err);
    }),
  );
};
