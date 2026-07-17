/** Unit tests for jwtInterceptor: token attachment, foreign-URL exclusion, and 401-refresh-failure redirect. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Router, provideRouter } from '@angular/router';
import { jwtInterceptor } from './jwt.interceptor';
import { AuthStore } from './auth.service';

describe('jwtInterceptor', () => {
  let http: HttpClient;
  let mock: HttpTestingController;
  let store: AuthStore;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(withInterceptors([jwtInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpClient);
    mock = TestBed.inject(HttpTestingController);
    store = TestBed.inject(AuthStore);
  });

  afterEach(() => mock.verify());

  it('attaches the access token to relative /api requests', () => {
    store.accessToken.set('ACCESS');
    http.get('/api/settings/tags').subscribe();
    const req = mock.expectOne('/api/settings/tags');
    expect(req.request.headers.get('Authorization')).toBe('Bearer ACCESS');
    req.flush([]);
  });

  it('does not attach the token to a foreign absolute URL containing /api/', () => {
    store.accessToken.set('ACCESS');
    http.get('https://evil.example/api/x').subscribe();
    const req = mock.expectOne('https://evil.example/api/x');
    expect(req.request.headers.has('Authorization')).toBe(false);
    req.flush({});
  });

  it('routes to /login when a 401 refresh fails', async () => {
    localStorage.setItem('jae_refresh', 'REFRESH');
    store.accessToken.set('STALE');
    const router = TestBed.inject(Router);
    const nav = vi.spyOn(router, 'navigateByUrl').mockResolvedValue(true);
    const tick = () => new Promise((r) => setTimeout(r, 0));

    http.get('/api/settings/tags').subscribe({ error: () => undefined });
    mock.expectOne('/api/settings/tags').flush(null, { status: 401, statusText: 'Unauthorized' });
    await tick();
    mock.expectOne((r) => r.url.startsWith('/api/auth/refresh')).flush(null, {
      status: 401,
      statusText: 'Unauthorized',
    });
    await tick();
    expect(nav).toHaveBeenCalledWith('/login');
  });
});
