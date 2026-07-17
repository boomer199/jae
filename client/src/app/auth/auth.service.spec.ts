/** Unit tests for AuthStore covering login token persistence and logout token clearing. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { AuthStore } from './auth.service';

describe('AuthStore', () => {
  let store: AuthStore;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    store = TestBed.inject(AuthStore);
    httpMock = TestBed.inject(HttpTestingController);
  });

  it('stores access token in memory and refresh token in localStorage on login', async () => {
    const p = store.login('a@example.com', 'hunter2length');
    httpMock.expectOne((r) => r.url.endsWith('/api/auth/login')).flush({
      access: 'ACCESS', refresh: 'REFRESH', user: { id: 1, email: 'a@example.com', display_name: 'A' },
    });
    await new Promise((resolve) => setTimeout(resolve, 0));
    httpMock
      .expectOne((r) => r.url.endsWith('/api/auth/me'))
      .flush({ user: { id: 1, email: 'a@example.com', display_name: 'A' }, setup: { has_api_key: false, role_type_count: 0 } });
    await p;
    expect(store.accessToken()).toBe('ACCESS');
    expect(localStorage.getItem('jae_refresh')).toBe('REFRESH');
    expect(store.setup()).toEqual({ has_api_key: false, role_type_count: 0 });
  });

  it('clears tokens on logout', () => {
    localStorage.setItem('jae_refresh', 'REFRESH');
    store.logout();
    expect(store.accessToken()).toBeNull();
    expect(localStorage.getItem('jae_refresh')).toBeNull();
  });
});
