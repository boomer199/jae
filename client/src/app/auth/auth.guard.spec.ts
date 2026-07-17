import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { authGuard } from './auth.guard';
import { AuthStore } from './auth.service';

function run(): boolean | ReturnType<Router['parseUrl']> {
  return TestBed.runInInjectionContext(() =>
    authGuard({} as ActivatedRouteSnapshot, {} as RouterStateSnapshot),
  ) as boolean | ReturnType<Router['parseUrl']>;
}

describe('authGuard', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('redirects to /login when no tokens', () => {
    const result = run();
    expect(String(result)).toContain('/login');
  });

  it('redirects to /welcome when authed but no role types', () => {
    const store = TestBed.inject(AuthStore);
    store.accessToken.set('ACCESS');
    store.setup.set({ has_api_key: false, role_type_count: 0 });
    expect(String(run())).toContain('/welcome');
  });

  it('allows when authed and setup complete', () => {
    const store = TestBed.inject(AuthStore);
    store.accessToken.set('ACCESS');
    store.setup.set({ has_api_key: true, role_type_count: 2 });
    expect(run()).toBe(true);
  });
});
