/** Unit tests for EmailsUnreadStore — fetches the unread count once on construction only when
 * authenticated, stays at 0 (no request) when logged out, and refresh() re-fetches on demand. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { EmailsUnreadStore } from './emails-unread.store';
import { AuthStore } from '../auth/auth.service';

function matchesUnreadCount(url: string): boolean {
  return url.endsWith('/api/emails/unread-count');
}

describe('EmailsUnreadStore', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('fetches the count on construction when an access token is present', () => {
    const auth = TestBed.inject(AuthStore);
    auth.accessToken.set('ACCESS');

    const store = TestBed.inject(EmailsUnreadStore);
    const http = TestBed.inject(HttpTestingController);
    http.expectOne((r) => matchesUnreadCount(r.url) && r.method === 'GET').flush({ count: 4 });

    expect(store.count()).toBe(4);
    http.verify();
  });

  it('does not fetch on construction when logged out (no access or refresh token)', () => {
    const store = TestBed.inject(EmailsUnreadStore);
    const http = TestBed.inject(HttpTestingController);
    http.expectNone((r) => matchesUnreadCount(r.url));
    expect(store.count()).toBe(0);
  });

  it('refresh() re-fetches and updates the exposed count', () => {
    const auth = TestBed.inject(AuthStore);
    auth.accessToken.set('ACCESS');

    const store = TestBed.inject(EmailsUnreadStore);
    const http = TestBed.inject(HttpTestingController);
    http.expectOne((r) => matchesUnreadCount(r.url) && r.method === 'GET').flush({ count: 2 });
    expect(store.count()).toBe(2);

    store.refresh();
    http.expectOne((r) => matchesUnreadCount(r.url) && r.method === 'GET').flush({ count: 5 });
    expect(store.count()).toBe(5);
  });

  it('refresh() also updates the exposed urgent count', () => {
    const auth = TestBed.inject(AuthStore);
    auth.accessToken.set('ACCESS');

    const store = TestBed.inject(EmailsUnreadStore);
    const http = TestBed.inject(HttpTestingController);
    http
      .expectOne((r) => matchesUnreadCount(r.url) && r.method === 'GET')
      .flush({ count: 5, urgent: 2 });

    expect(store.count()).toBe(5);
    expect(store.urgent()).toBe(2);
  });
});
