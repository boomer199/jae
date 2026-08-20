/** Route guard for /admin — probes GET /api/admin/stats; a 403 (non-admin) redirects to
 * /dashboard so non-admins never reach the console. */
import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AdminService } from '../api/services/admin.service';

export const adminGuard: CanActivateFn = async () => {
  const api = inject(AdminService);
  const router = inject(Router);
  try {
    await firstValueFrom(api.adminGetStats());
    return true;
  } catch {
    return router.parseUrl('/dashboard');
  }
};
