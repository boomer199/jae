/** Unit tests for the app route table — covers auth-gated redirects and route composition. */

import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { routes } from './app.routes';
import { NAV_GROUPS } from './shell/nav';
import { AuthStore } from './auth/auth.service';

describe('app routes', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes, withComponentInputBinding()),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const store = TestBed.inject(AuthStore);
    store.accessToken.set('ACCESS');
    store.setup.set({ has_api_key: true, role_type_count: 2 });
  });

  it('redirects the empty path to /dashboard', async () => {
    const harness = await RouterTestingHarness.create('/');
    expect(harness.routeNativeElement?.textContent).toContain('Dashboard');
  });

  it('resolves every nav path to a page with a heading', async () => {
    const harness = await RouterTestingHarness.create();
    for (const item of NAV_GROUPS.flatMap((g) => g.items)) {
      await harness.navigateByUrl(item.path);
      const h1 = harness.routeNativeElement?.querySelector('h1');
      expect(h1?.textContent, `no h1 for ${item.path}`).toBeTruthy();
    }
  });

  it('shows the public homepage to an unauthenticated visitor at the root', async () => {
    TestBed.inject(AuthStore).logout();
    const harness = await RouterTestingHarness.create('/');
    expect(harness.routeNativeElement?.textContent).toContain('What JAE does');
  });
});
