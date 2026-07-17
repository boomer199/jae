/**
 * HTTP interceptor that attaches the bearer token to /api requests and
 * transparently retries once via refresh on a 401, else routes to /login.
 */
import { HttpInterceptorFn, HttpErrorResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { AuthStore } from './auth.service';

const isApi = (url: string) => url.startsWith('/api/');

export const jwtInterceptor: HttpInterceptorFn = (req, next) => {
  const store = inject(AuthStore);
  const router = inject(Router);

  const bearer = (token: string) => req.clone({ setHeaders: { Authorization: `Bearer ${token}` } });

  let authed = req;
  if (req.url.startsWith('/api/auth/refresh')) {
    const token = store.refreshToken;
    if (token) authed = bearer(token);
  } else if (isApi(req.url) && !req.url.startsWith('/api/auth/login') && !req.url.startsWith('/api/auth/register')) {
    const token = store.accessToken();
    if (token) authed = bearer(token);
  }

  const noRetry = ['/api/auth/login', '/api/auth/register', '/api/auth/refresh'].some((p) =>
    req.url.startsWith(p),
  );

  return next(authed).pipe(
    catchError((err: HttpErrorResponse) => {
      if (err.status === 401 && store.refreshToken && !noRetry) {
        return from(store.refresh()).pipe(
          switchMap((ok) => {
            if (!ok) {
              router.navigateByUrl('/login');
              return throwError(() => err);
            }
            const retried = bearer(store.accessToken()!);
            return next(retried);
          }),
        );
      }
      return throwError(() => err);
    }),
  );
};
