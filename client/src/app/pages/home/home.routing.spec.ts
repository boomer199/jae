/** Routing test — the two '' routes disambiguated by publicHomeGuard: logged-out visitors land on
 * the marketing homepage; authenticated visitors fall through to the shell and redirect to dashboard. */
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, RouterOutlet, Routes, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { HomeComponent } from './home.component';
import { publicHomeGuard } from '../../auth/public-home.guard';
import { AuthStore } from '../../auth/auth.service';

@Component({ selector: 'jae-stub-shell', template: '<router-outlet />', imports: [RouterOutlet] })
class StubShellComponent {}

@Component({ selector: 'jae-stub-dashboard', template: 'DASHBOARD' })
class StubDashboardComponent {}

@Component({ selector: 'jae-test-host', template: '<router-outlet />', imports: [RouterOutlet] })
class TestHostComponent {}

const routes: Routes = [
  { path: '', component: HomeComponent, canMatch: [publicHomeGuard] },
  {
    path: '',
    component: StubShellComponent,
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      { path: 'dashboard', component: StubDashboardComponent },
    ],
  },
];

async function navigateHome() {
  const fixture = TestBed.createComponent(TestHostComponent);
  const router = TestBed.inject(Router);
  await router.navigateByUrl('/');
  await fixture.whenStable();
  fixture.detectChanges();
  return { fixture, router };
}

describe('public homepage routing', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('shows the homepage at / when logged out', async () => {
    const { fixture, router } = await navigateHome();
    expect(router.url).toBe('/');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('What JAE does');
  });

  it('redirects / to the dashboard when logged in', async () => {
    TestBed.inject(AuthStore).accessToken.set('ACCESS');
    const { fixture, router } = await navigateHome();
    expect(router.url).toBe('/dashboard');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('DASHBOARD');
  });
});
