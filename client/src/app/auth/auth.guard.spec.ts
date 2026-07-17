/** Unit tests for authGuard covering unauthenticated, incomplete-setup, and reload/refresh flows. */
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, provideRouter } from '@angular/router';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { jwtInterceptor } from './jwt.interceptor';
import { authGuard } from './auth.guard';
import { AuthStore } from './auth.service';

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function run(): Promise<boolean | ReturnType<Router['parseUrl']>> {
  return TestBed.runInInjectionContext(() =>
    authGuard({} as ActivatedRouteSnapshot, {} as RouterStateSnapshot),
  ) as Promise<boolean | ReturnType<Router['parseUrl']>>;
}

describe('authGuard', () => {
  let httpMock: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(withInterceptors([jwtInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    httpMock = TestBed.inject(HttpTestingController);
  });

  it('redirects to /login when no tokens', async () => {
    const result = await run();
    expect(String(result)).toContain('/login');
  });

  it('redirects to /welcome when authed but no role types', async () => {
    const store = TestBed.inject(AuthStore);
    store.accessToken.set('ACCESS');
    store.setup.set({ has_api_key: false, role_type_count: 0 });
    expect(String(await run())).toContain('/welcome');
  });

  it('allows when authed and setup complete', async () => {
    const store = TestBed.inject(AuthStore);
    store.accessToken.set('ACCESS');
    store.setup.set({ has_api_key: true, role_type_count: 2 });
    expect(await run()).toBe(true);
  });

  it('rehydrates setup from /me on a fresh reload (access token in memory reset, refresh token persisted) and allows when setup is complete', async () => {
    localStorage.setItem('jae_refresh', 'REFRESH');
    const resultPromise = run();

    await tick();
    httpMock.expectOne((r) => r.url.endsWith('/api/auth/me')).flush(null, {
      status: 401,
      statusText: 'Unauthorized',
    });

    await tick();
    httpMock
      .expectOne((r) => r.url.endsWith('/api/auth/refresh'))
      .flush({ access: 'NEW_ACCESS' });

    await tick();
    httpMock
      .expectOne((r) => r.url.endsWith('/api/auth/me'))
      .flush({
        user: { id: 1, email: 'a@example.com', display_name: 'A' },
        setup: { has_api_key: true, role_type_count: 2 },
      });

    expect(await resultPromise).toBe(true);
    const store = TestBed.inject(AuthStore);
    expect(store.setup()).toEqual({ has_api_key: true, role_type_count: 2 });
  });

  it('rehydrates setup from /me on a fresh reload and redirects to /welcome when role types are still zero', async () => {
    localStorage.setItem('jae_refresh', 'REFRESH');
    const resultPromise = run();

    await tick();
    httpMock.expectOne((r) => r.url.endsWith('/api/auth/me')).flush(null, {
      status: 401,
      statusText: 'Unauthorized',
    });

    await tick();
    httpMock
      .expectOne((r) => r.url.endsWith('/api/auth/refresh'))
      .flush({ access: 'NEW_ACCESS' });

    await tick();
    httpMock
      .expectOne((r) => r.url.endsWith('/api/auth/me'))
      .flush({
        user: { id: 1, email: 'a@example.com', display_name: 'A' },
        setup: { has_api_key: false, role_type_count: 0 },
      });

    expect(String(await resultPromise)).toContain('/welcome');
  });

  it('redirects to /login when the persisted refresh token is no longer valid', async () => {
    localStorage.setItem('jae_refresh', 'STALE');
    const resultPromise = run();

    await tick();
    httpMock.expectOne((r) => r.url.endsWith('/api/auth/me')).flush(null, {
      status: 401,
      statusText: 'Unauthorized',
    });

    await tick();
    httpMock.expectOne((r) => r.url.endsWith('/api/auth/refresh')).flush(null, {
      status: 401,
      statusText: 'Unauthorized',
    });

    expect(String(await resultPromise)).toContain('/login');
  });
});
