import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { routes } from './app.routes';
import { NAV_GROUPS } from './shell/nav';

describe('app routes', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes, withComponentInputBinding()),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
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
});
