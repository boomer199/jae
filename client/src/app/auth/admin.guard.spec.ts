/** Unit tests for adminGuard — allows when the loaded /me setup marks the user an admin, and
 * redirects everyone else to /dashboard. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { adminGuard } from './admin.guard';
import { AuthStore } from './auth.service';

function run(): Promise<boolean | ReturnType<Router['parseUrl']>> {
  return TestBed.runInInjectionContext(() =>
    adminGuard({} as ActivatedRouteSnapshot, {} as RouterStateSnapshot),
  ) as Promise<boolean | ReturnType<Router['parseUrl']>>;
}

describe('adminGuard', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
  });

  it('allows an admin (loaded setup says is_admin)', async () => {
    const auth = TestBed.inject(AuthStore);
    auth.setup.set({ has_api_key: true, role_type_count: 1, is_admin: true });
    expect(await run()).toBe(true);
  });

  it('redirects a non-admin to /dashboard', async () => {
    const auth = TestBed.inject(AuthStore);
    auth.setup.set({ has_api_key: true, role_type_count: 1, is_admin: false });
    expect(String(await run())).toContain('/dashboard');
  });

  it('loads /me once when setup is not yet available, then checks admin', async () => {
    const auth = TestBed.inject(AuthStore);
    // setup starts null; loadMe is stubbed to populate an admin setup.
    const loadMe = vi.spyOn(auth, 'loadMe').mockImplementation(async () => {
      auth.setup.set({ has_api_key: true, role_type_count: 1, is_admin: true });
    });
    expect(await run()).toBe(true);
    expect(loadMe).toHaveBeenCalledTimes(1);
  });
});
