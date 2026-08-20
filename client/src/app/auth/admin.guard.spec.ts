/** Unit tests for adminGuard — allows when GET /api/admin/stats succeeds, redirects to /dashboard
 * when it 403s (the non-admin path). */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { adminGuard } from './admin.guard';
import { AdminService } from '../api/services/admin.service';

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

  it('allows an admin (stats probe succeeds)', async () => {
    vi.spyOn(TestBed.inject(AdminService), 'adminGetStats').mockReturnValue(of({}));
    expect(await run()).toBe(true);
  });

  it('redirects a non-admin to /dashboard (stats probe 403s)', async () => {
    vi.spyOn(TestBed.inject(AdminService), 'adminGetStats').mockReturnValue(
      throwError(() => ({ status: 403 })),
    );
    expect(String(await run())).toContain('/dashboard');
  });
});
