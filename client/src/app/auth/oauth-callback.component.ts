/** OAuth landing page — reads the access/refresh JWTs the Google callback placed in the URL
 * fragment, stores them via AuthStore, then routes into the app (or back to /login on failure). */
import { ChangeDetectionStrategy, Component, OnInit, inject } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthStore } from './auth.service';

@Component({
  selector: 'jae-oauth-callback',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<div class="flex min-h-dvh items-center justify-center bg-bg text-sm text-muted">
    Signing you in…
  </div>`,
})
export class OauthCallbackComponent implements OnInit {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  async ngOnInit(): Promise<void> {
    const params = new URLSearchParams(this.route.snapshot.fragment ?? '');
    const access = params.get('access');
    const refresh = params.get('refresh');
    if (!access || !refresh) {
      await this.router.navigateByUrl('/login');
      return;
    }
    try {
      await this.auth.completeOAuth(access, refresh);
      await this.router.navigateByUrl('/dashboard');
    } catch {
      await this.router.navigateByUrl('/login');
    }
  }
}
